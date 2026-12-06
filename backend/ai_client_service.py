"""HTTP client for the Colab GPU AI server (ASR + LLM) exposed through a Cloudflare quick tunnel."""

from __future__ import annotations

import logging
import os
import re
import threading
import time
from typing import Any

import requests

logger = logging.getLogger("uvicorn.error.fieldecho")

SECRET_HEADER = "X-FieldEcho-Secret"
OFFLINE_CACHE_S = 20.0
HEALTH_TIMEOUT_S = 5
ASR_TIMEOUT_S = 60

# Provider name -> served over HTTP by the server at AI_SERVER_URL (D2 contract).
# Extension point: add another provider (e.g. "huawei") here together with its client calls.
_PROVIDERS: dict[str, bool] = {
    "colab": True,
    "none": False,
}

_AUDIO_MIME = {
    "webm": "audio/webm",
    "ogg": "audio/ogg",
    "oga": "audio/ogg",
    "m4a": "audio/mp4",
    "mp4": "audio/mp4",
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
}


_SENTENCE_END_RE = re.compile(r"[។៕!?\n]|(?<!\d)\.")
_TRAILING_LIST_MARKER_RE = re.compile(r"\s*\d+[.)]?\s*$")


def trim_to_last_sentence(text: str) -> str:
    """Cut a reply that hit max_new_tokens back to its last complete sentence ("" if there is none).
    Sentence ends: ។ ៕ ! ? newline, or a "." not preceded by a digit (so "1." list markers do not count)."""
    ends = [m.end() for m in _SENTENCE_END_RE.finditer(text or "")]
    if not ends:
        return ""
    cut = text[: ends[-1]].rstrip()
    return _TRAILING_LIST_MARKER_RE.sub("", cut).strip()


class AiUnavailable(Exception):
    """The AI server (or the selected provider) cannot answer right now."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class AiClient:
    """Calls the Colab server for ASR (/asr) and LLM (/chat); caches the offline state for 20 s."""

    def __init__(self) -> None:
        self.base_url = os.getenv("AI_SERVER_URL", "").strip().rstrip("/")
        self._secret = os.getenv("AI_SERVER_SECRET", "").strip()
        self.timeout = float(os.getenv("AI_REQUEST_TIMEOUT", "90") or 90)
        self.asr_provider = os.getenv("ASR_PROVIDER", "colab").strip().lower() or "colab"
        self.llm_provider = os.getenv("LLM_PROVIDER", "colab").strip().lower() or "colab"
        for kind, provider in (("ASR", self.asr_provider), ("LLM", self.llm_provider)):
            if provider not in _PROVIDERS:
                logger.warning("%s_PROVIDER=%s is not supported; %s is treated as unavailable.", kind, provider, kind)

        self._lock = threading.Lock()
        self._state: str | None = None  # "online" | "offline" | None (never probed)
        self._detail: str | None = None
        self._state_until = 0.0

    # ── State ────────────────────────────────────────────────────────────────

    @property
    def server_configured(self) -> bool:
        return bool(self.base_url)

    def _provider_enabled(self, provider: str) -> bool:
        return _PROVIDERS.get(provider, False)

    def _any_provider_enabled(self) -> bool:
        return self._provider_enabled(self.asr_provider) or self._provider_enabled(self.llm_provider)

    def _static_detail(self) -> str | None:
        """Reason the AI is unavailable without any network call, or None if a probe is needed."""
        if not self._any_provider_enabled():
            return "provider_disabled"
        if not self.server_configured:
            return "not_configured"
        return None

    def _mark_offline(self, detail: str) -> None:
        with self._lock:
            if self._state != "offline":
                logger.warning("AI server is offline (%s); answering from the knowledge base.", detail)
            self._state, self._detail = "offline", detail
            self._state_until = time.monotonic() + OFFLINE_CACHE_S

    def _mark_online(self) -> None:
        with self._lock:
            if self._state == "offline":
                logger.info("AI server is back online.")
            self._state, self._detail = "online", None
            self._state_until = time.monotonic() + OFFLINE_CACHE_S

    def _cached_offline(self) -> bool:
        with self._lock:
            return self._state == "offline" and time.monotonic() < self._state_until

    def _headers(self) -> dict[str, str]:
        return {SECRET_HEADER: self._secret}

    # ── Health ───────────────────────────────────────────────────────────────

    def health(self, force: bool = False) -> dict[str, Any]:
        """AI status. force=True always probes GET /health; otherwise a result younger than 20 s is reused."""
        detail = self._static_detail()
        if detail is None:
            with self._lock:
                fresh = self._state is not None and time.monotonic() < self._state_until
                cached_state, cached_detail = self._state, self._detail
            if fresh and not force:
                detail = cached_detail if cached_state == "offline" else None
            else:
                detail = self._probe()

        online = detail is None
        return {
            "ai_online": online,
            "server_configured": self.server_configured,
            "detail": detail,
            "asr": {"provider": self.asr_provider, "online": online and self._provider_enabled(self.asr_provider)},
            "llm": {"provider": self.llm_provider, "online": online and self._provider_enabled(self.llm_provider)},
        }

    def _probe(self) -> str | None:
        """GET /health; returns None when online, else the offline detail string."""
        try:
            resp = requests.get(f"{self.base_url}/health", headers=self._headers(), timeout=HEALTH_TIMEOUT_S)
        except requests.RequestException as exc:
            logger.debug("AI health probe failed: %s", type(exc).__name__)
            self._mark_offline("unreachable")
            return "unreachable"
        if resp.status_code == 401:
            self._mark_offline("unauthorized")
            return "unauthorized"
        try:
            data = resp.json() if resp.status_code == 200 else None
        except ValueError:
            data = None
        if not isinstance(data, dict) or data.get("ready") is False:
            detail = "not_ready" if isinstance(data, dict) else "unreachable"
            self._mark_offline(detail)
            return detail
        self._mark_online()
        return None

    def is_online(self) -> bool:
        return bool(self.health(force=False)["ai_online"])

    def asr_available(self) -> bool:
        """True unless ASR is disabled/unconfigured or the server failed in the last 20 s (no network call)."""
        return (
            self._provider_enabled(self.asr_provider)
            and self.server_configured
            and not self._cached_offline()
        )

    def llm_available(self) -> bool:
        return (
            self._provider_enabled(self.llm_provider)
            and self.server_configured
            and not self._cached_offline()
        )

    # ── Inference calls ──────────────────────────────────────────────────────

    def _post(self, path: str, timeout: float, **kwargs: Any) -> requests.Response:
        try:
            resp = requests.post(f"{self.base_url}{path}", headers=self._headers(), timeout=timeout, **kwargs)
        except requests.RequestException as exc:
            self._mark_offline("unreachable")
            raise AiUnavailable("unreachable") from exc
        if resp.status_code == 401:
            self._mark_offline("unauthorized")
            raise AiUnavailable("unauthorized")
        if resp.status_code >= 500 or resp.status_code not in (200, 400):
            self._mark_offline("unreachable")
            raise AiUnavailable("unreachable")
        return resp

    def transcribe(self, audio: bytes, filename: str, language: str = "auto") -> dict[str, Any]:
        """POST /asr -> {"text", "language", "language_probability", "duration_s"}."""
        if not self.asr_available():
            raise AiUnavailable(self._unavailable_reason(self.asr_provider))
        ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        mime = _AUDIO_MIME.get(ext, "application/octet-stream")
        resp = self._post(
            "/asr",
            ASR_TIMEOUT_S,
            files={"file": (filename, audio, mime)},
            data={"language": language if language in ("km", "en") else "auto"},
        )
        if resp.status_code == 400:
            # Empty or undecodable audio: the server is fine, the clip has no usable speech.
            self._mark_online()
            fallback_lang = language if language in ("km", "en") else "km"
            return {"text": "", "language": fallback_lang, "language_probability": 0.0, "duration_s": 0.0}
        data = self._json(resp)
        self._mark_online()
        detected = data.get("language")
        return {
            "text": str(data.get("text") or "").strip(),
            "language": detected if detected in ("km", "en") else "km",
            "language_probability": float(data.get("language_probability") or 0.0),
            "duration_s": float(data.get("duration_s") or 0.0),
        }

    def generate(self, messages: list[dict[str, str]], max_new_tokens: int = 256) -> str:
        """POST /chat -> reply text."""
        if not self.llm_available():
            raise AiUnavailable(self._unavailable_reason(self.llm_provider))
        resp = self._post("/chat", self.timeout, json={"messages": messages, "max_new_tokens": max_new_tokens})
        if resp.status_code == 400:
            raise AiUnavailable("bad_request")
        data = self._json(resp)
        self._mark_online()
        reply = str(data.get("reply") or "").strip()
        if data.get("finish_reason") == "length":
            reply = trim_to_last_sentence(reply)
            logger.info("LLM reply reached max_new_tokens; trimmed to the last complete sentence.")
        return reply

    def _json(self, resp: requests.Response) -> dict[str, Any]:
        try:
            data = resp.json()
        except ValueError as exc:
            self._mark_offline("unreachable")
            raise AiUnavailable("unreachable") from exc
        if not isinstance(data, dict):
            self._mark_offline("unreachable")
            raise AiUnavailable("unreachable")
        return data

    def _unavailable_reason(self, provider: str) -> str:
        if not self._provider_enabled(provider):
            return "provider_disabled"
        if not self.server_configured:
            return "not_configured"
        with self._lock:
            return self._detail or "unreachable"
