"""Shared pytest setup: test env vars are set BEFORE any backend import (dotenv never overrides them)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

os.environ.update(
    {
        "TELEGRAM_CHAT_ENABLED": "false",
        "TELEGRAM_BOT_TOKEN": "",
        "TELEGRAM_CHAT_ID": "",
        "TELEGRAM_AUTO_ALERT": "false",
        "AI_SERVER_URL": "http://ai.test",
        "AI_SERVER_SECRET": "test-secret",
        "ASR_PROVIDER": "colab",
        "LLM_PROVIDER": "colab",
        "TTS_PROVIDER": "edge",
        "DRONE_MODE": "demo",
    }
)


@pytest.fixture(scope="session")
def app_client():
    """TestClient without a `with` block, so the lifespan (and any background poller) never starts."""
    from fastapi.testclient import TestClient

    import backend.app

    return TestClient(backend.app.app)


@pytest.fixture
def tg_service(tmp_path, monkeypatch):
    import backend.telegram_service as tg

    monkeypatch.setattr(tg, "CONFIG_PATH", tmp_path / "telegram_config.json")
    monkeypatch.setattr(tg, "QUEUE_DIR", tmp_path / "queued_alerts")
    return tg.TelegramAlertService()


# ── Mocked Colab AI server, TTS and chat app ─────────────────────────────────

TEST_SECRET = "test-secret"
FAKE_KM_REPLY = "នេះជាចម្លើយពី AI អំពីជំងឺស្រូវ។"
FAKE_EN_REPLY = "This is the AI answer about the rice disease."


class FakeResponse:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload
        self.text = json.dumps(payload)

    def json(self):
        return self._payload


class FakeAiServer:
    """Routes requests.get/post for http://ai.test/{health,asr,chat}; checks the secret header."""

    def __init__(self):
        self.mode = "online"  # online | offline | unauthorized
        self.calls: list[dict] = []
        self.chat_reply: str | None = None  # None -> reply in the language of the last user message
        self.finish_reason = "stop"
        self.asr_result = {"text": "តើខ្ញុំគួរធ្វើអ្វី?", "language": "km", "language_probability": 0.97, "duration_s": 2.1}

    def paths(self, path: str) -> list[dict]:
        return [c for c in self.calls if c["path"] == path]

    def _route(self, method, url, headers=None, timeout=None, **kwargs):
        import requests

        assert url.startswith("http://ai.test/"), url
        path = url[len("http://ai.test"):]
        self.calls.append({"method": method, "path": path, "headers": dict(headers or {}), "timeout": timeout, **kwargs})
        if self.mode == "offline":
            raise requests.ConnectionError(f"Failed to connect to {url}")
        if self.mode == "unauthorized" or (headers or {}).get("X-FieldEcho-Secret") != TEST_SECRET:
            return FakeResponse(401, {"detail": "unauthorized"})
        if method == "GET" and path == "/health":
            return FakeResponse(200, {
                "ok": True, "ready": True, "device": "cuda",
                "asr_model": "seanghay/whisper-small-khmer-v2", "lid_model": "openai/whisper-small",
                "llm_model": "SeaLLMs/SeaLLMs-v3-7B-Chat",
            })
        if method == "POST" and path == "/asr":
            return FakeResponse(200, dict(self.asr_result))
        if method == "POST" and path == "/chat":
            reply = self.chat_reply
            if reply is None:
                from backend.knowledge_service import detect_language

                last_user = [m for m in kwargs["json"]["messages"] if m["role"] == "user"][-1]["content"]
                reply = FAKE_KM_REPLY if detect_language(last_user) == "km" else FAKE_EN_REPLY
            return FakeResponse(200, {"reply": reply, "finish_reason": self.finish_reason, "elapsed_ms": 5})
        return FakeResponse(404, {"detail": "not found"})

    def get(self, url, **kwargs):
        return self._route("GET", url, **kwargs)

    def post(self, url, **kwargs):
        return self._route("POST", url, **kwargs)


@pytest.fixture
def fake_ai(monkeypatch):
    import requests

    import backend.ai_client_service as ai_mod

    server = FakeAiServer()
    fake_requests = SimpleNamespace(
        get=server.get,
        post=server.post,
        RequestException=requests.RequestException,
        ConnectionError=requests.ConnectionError,
        Timeout=requests.Timeout,
        Response=requests.Response,
    )
    monkeypatch.setattr(ai_mod, "requests", fake_requests)
    return server


@pytest.fixture
def fake_tts(tmp_path, monkeypatch):
    """edge-tts writes b"ID3fake", ffmpeg writes b"OggS"; the audio cache lives in tmp_path."""
    import backend.tts_service as tts_mod

    state = SimpleNamespace(
        audio_dir=tmp_path / "audio_clips", edge_calls=[], ffmpeg_calls=[], edge_fail=False, ffmpeg_fail=False,
        edge_fail_times=0, edge_exc=None,
    )
    state.audio_dir.mkdir()

    def fake_edge_save(self, text, voice, out_path):
        state.edge_calls.append((text, voice))
        if state.edge_fail or state.edge_fail_times > 0:
            if state.edge_fail_times > 0:
                state.edge_fail_times -= 1
            raise state.edge_exc or RuntimeError("edge-tts 429 Too Many Requests")
        Path(out_path).write_bytes(b"ID3fake")

    def fake_run_ffmpeg(self, args):
        state.ffmpeg_calls.append(list(args))
        if state.ffmpeg_fail:
            raise RuntimeError("ffmpeg failed")
        Path(args[-1]).write_bytes(b"OggS")

    monkeypatch.setattr(tts_mod, "AUDIO_DIR", state.audio_dir)
    monkeypatch.setattr(tts_mod, "EDGE_RETRY_DELAYS_S", (0.0, 0.0))
    monkeypatch.setattr(tts_mod.TtsService, "_edge_save", fake_edge_save)
    monkeypatch.setattr(tts_mod.TtsService, "_run_ffmpeg", fake_run_ffmpeg)
    monkeypatch.setenv("FFMPEG_PATH", "/fake/ffmpeg")
    return state


def make_diagnosis(label: str = "blast", confidence: float = 0.91, uncertain: bool = False) -> dict:
    return {
        "top_label": "Uncertain" if uncertain else label,
        "raw_top_label": label,
        "top_confidence": confidence,
        "is_uncertain": uncertain,
    }


@pytest.fixture
def chat_app(app_client, fake_ai, fake_tts, monkeypatch):
    """Fresh ChatService on the fakes, patched into backend.app; /api/ai/audio served from tmp_path."""
    import backend.app
    from backend.ai_client_service import AiClient
    from backend.chat_service import ChatService
    from backend.knowledge_service import KnowledgeService
    from backend.tts_service import TtsService

    service = ChatService(AiClient(), TtsService(), KnowledgeService())
    monkeypatch.setattr(backend.app, "chat_service", service)
    monkeypatch.setattr(backend.app, "_last_analysis_meta", None)
    for route in backend.app.app.routes:
        if getattr(route, "path", None) == "/api/ai/audio":
            monkeypatch.setattr(route.app, "directory", str(fake_tts.audio_dir))
            monkeypatch.setattr(route.app, "all_directories", [str(fake_tts.audio_dir)])

    def set_diagnosis(label: str = "blast", confidence: float = 0.91, uncertain: bool = False) -> dict:
        diagnosis = make_diagnosis(label, confidence, uncertain)
        monkeypatch.setattr(backend.app, "_last_analysis_meta", diagnosis)
        return diagnosis

    return SimpleNamespace(client=app_client, service=service, ai=fake_ai, tts=fake_tts, set_diagnosis=set_diagnosis)
