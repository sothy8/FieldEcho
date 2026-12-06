"""Text-to-speech with edge-tts (Khmer/English voices), mp3 cache by text hash, OGG/Opus for Telegram."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import shutil
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from backend.knowledge_service import detect_language

logger = logging.getLogger("uvicorn.error.fieldecho")

BACKEND_DIR = Path(__file__).resolve().parent
AUDIO_DIR = BACKEND_DIR / "audio_clips"
AUDIO_DIR.mkdir(parents=True, exist_ok=True)
AUDIO_URL_PREFIX = "/api/ai/audio/"

EDGE_TIMEOUT_S = 20
# Pauses between edge-tts attempts (3 attempts in total): the service rate-limits bursts with HTTP 429.
EDGE_RETRY_DELAYS_S = (1.0, 3.0)
FFMPEG_TIMEOUT_S = 30
HOMEBREW_FFMPEG = Path("/opt/homebrew/bin/ffmpeg")
_SUPPORTED_PROVIDERS = ("edge", "none")

TTS_UNAVAILABLE_KH = "សេវាសំឡេងមិនទាន់ឆ្លើយតបទេ។ សូមចុច «ស្ដាប់» ម្ដងទៀតបន្តិចទៀត។"


class TtsUnavailable(Exception):
    """Speech could not be produced and no cached clip exists."""


class TtsService:
    def __init__(self, provider: str | None = None, voice_km: str | None = None, voice_en: str | None = None) -> None:
        self.provider = (provider or os.getenv("TTS_PROVIDER", "edge")).strip().lower() or "edge"
        self.voice_km = (voice_km or os.getenv("TTS_VOICE_KM", "")).strip() or "km-KH-SreymomNeural"
        self.voice_en = (voice_en or os.getenv("TTS_VOICE_EN", "")).strip() or "en-US-JennyNeural"
        self._ffmpeg_env = os.getenv("FFMPEG_PATH", "").strip()
        if self.provider not in _SUPPORTED_PROVIDERS:
            logger.warning("TTS_PROVIDER=%s is not supported; only cached audio clips will be served.", self.provider)

    def voice_for(self, language: str) -> str:
        return self.voice_en if language == "en" else self.voice_km

    @staticmethod
    def cache_name(voice: str, text: str) -> str:
        return hashlib.sha1(f"{voice}|{text}".encode("utf-8")).hexdigest()[:20] + ".mp3"

    def synthesize(self, text: str, language: str = "auto") -> dict[str, Any]:
        """Return {"audio_url", "path", "voice", "language", "cached"}; raises TtsUnavailable."""
        text = (text or "").strip()
        if not text:
            raise TtsUnavailable("empty_text")
        lang = language if language in ("km", "en") else detect_language(text)
        voice = self.voice_for(lang)
        path = AUDIO_DIR / self.cache_name(voice, text)
        result = {"audio_url": AUDIO_URL_PREFIX + path.name, "path": path, "voice": voice, "language": lang}

        if path.exists() and path.stat().st_size > 0:
            return {**result, "cached": True}
        if self.provider != "edge":
            raise TtsUnavailable("provider_disabled")

        delays = tuple(EDGE_RETRY_DELAYS_S)
        attempts = len(delays) + 1
        for attempt in range(1, attempts + 1):
            tmp = path.with_name(f"{path.stem}.{uuid.uuid4().hex[:8]}.tmp")
            try:
                self._edge_save(text, voice, tmp)
                if not tmp.exists() or tmp.stat().st_size == 0:
                    raise RuntimeError("edge-tts produced no audio")
                os.replace(tmp, path)
                return {**result, "cached": False}
            except Exception as exc:
                status = getattr(exc, "status", None)
                detail = f"{type(exc).__name__}{f' {status}' if status else ''}"
                # A timeout usually means no internet: retrying would only slow the offline answer down.
                if isinstance(exc, TimeoutError) or attempt == attempts:
                    logger.warning("TTS synthesis failed (%s).", detail)
                    raise TtsUnavailable("synthesis_failed") from exc
                logger.info("TTS attempt %d failed (%s); retrying.", attempt, detail)
            finally:
                if tmp.exists():
                    tmp.unlink(missing_ok=True)
            time.sleep(delays[attempt - 1])
        raise TtsUnavailable("synthesis_failed")  # unreachable: the loop returns or raises

    def _edge_save(self, text: str, voice: str, out_path: Path) -> None:
        """edge-tts is async; run it on a fresh loop (in a worker thread if this thread already has one)."""
        import edge_tts

        async def _save() -> None:
            await asyncio.wait_for(edge_tts.Communicate(text, voice).save(str(out_path)), timeout=EDGE_TIMEOUT_S)

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            asyncio.run(_save())
            return
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(lambda: asyncio.run(_save())).result()

    # ── Telegram voice notes ─────────────────────────────────────────────────

    def ffmpeg_path(self) -> str | None:
        if self._ffmpeg_env:
            return self._ffmpeg_env
        found = shutil.which("ffmpeg")
        if found:
            return found
        return str(HOMEBREW_FFMPEG) if HOMEBREW_FFMPEG.exists() else None

    def to_telegram_voice(self, mp3_path: Path) -> Path | None:
        """Convert a cached mp3 to OGG/Opus (cached next to it); None if ffmpeg is missing or fails."""
        mp3_path = Path(mp3_path)
        ogg = mp3_path.with_suffix(".ogg")
        if ogg.exists() and ogg.stat().st_size > 0:
            return ogg
        ffmpeg = self.ffmpeg_path()
        if not ffmpeg:
            logger.warning("ffmpeg not found; Telegram replies fall back to mp3 audio.")
            return None
        tmp = ogg.with_name(f"{ogg.stem}.{uuid.uuid4().hex[:8]}.tmp")
        args = [
            ffmpeg, "-y", "-loglevel", "error", "-i", str(mp3_path),
            "-ac", "1", "-ar", "48000", "-c:a", "libopus", "-b:a", "32k", "-f", "ogg", str(tmp),
        ]
        try:
            self._run_ffmpeg(args)
            if not tmp.exists() or tmp.stat().st_size == 0:
                raise RuntimeError("ffmpeg produced no output")
            os.replace(tmp, ogg)
            return ogg
        except Exception as exc:
            tmp.unlink(missing_ok=True)
            logger.warning("mp3 -> OGG conversion failed (%s).", type(exc).__name__)
            return None

    def _run_ffmpeg(self, args: list[str]) -> None:
        subprocess.run(args, check=True, capture_output=True, timeout=FFMPEG_TIMEOUT_S)
