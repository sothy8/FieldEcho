"""Two-way Telegram chat: long-polling getUpdates thread, text/voice questions, text + voice-note replies."""

from __future__ import annotations

import logging
import re
import threading
import time
from collections import deque
from typing import Any, Callable

import requests

from backend.chat_service import ChatService
from backend.telegram_service import TelegramAlertService
from backend.tts_service import TtsService, TtsUnavailable

logger = logging.getLogger("uvicorn.error.fieldecho")

API_BASE = "https://api.telegram.org"
POLL_TIMEOUT_S = 25
HTTP_EXTRA_TIMEOUT_S = 10  # requests timeout = long-poll timeout + 10 s (35 s by default)
BACKOFF_START_S = 5
BACKOFF_MAX_S = 30
NO_TOKEN_SLEEP_S = 5
STALE_AFTER_S = 600
MAX_VOICE_SECONDS = 120
MAX_VOICE_BYTES = 20 * 1024 * 1024
MAX_TEXT_CHARS = 4000
HISTORY_TURNS = 6

# Khmer bot texts (machine-drafted, pending native-speaker review)
KM_WELCOME = (
    "សួស្ដី! ខ្ញុំជាជំនួយការ AI របស់ FieldEcho សម្រាប់ជំងឺស្លឹកស្រូវ។\n"
    "សូមផ្ញើសំណួររបស់អ្នកជាអក្សរ ឬជាសារជាសំឡេង ហើយខ្ញុំនឹងឆ្លើយតបជាអក្សរ និងជាសំឡេង។\n"
    "ខ្ញុំប្រើលទ្ធផលស្កេនស្លឹកស្រូវចុងក្រោយ ដើម្បីជួយឆ្លើយ។\n\n"
    "Hello! Ask me about rice leaf diseases by text or voice message, in Khmer or English."
)
KM_UNSUPPORTED = "សូមផ្ញើសំណួររបស់អ្នកជាអក្សរ ឬជាសារជាសំឡេង។"
KM_TOO_LONG = "សារជាសំឡេងវែងពេក។ សូមផ្ញើសារជាសំឡេងដែលខ្លីជាង ២ នាទី។"
KM_VOICE_FAILED = "មិនអាចដំណើរការសារជាសំឡេងរបស់អ្នកបានទេ។ សូមព្យាយាមម្ដងទៀត។"

_TOKEN_URL_RE = re.compile(r"bot\d+:[A-Za-z0-9_-]+")


class TelegramApiError(Exception):
    """Telegram answered with ok=false or a non-200 status."""


class TelegramChatBot:
    """Answers text and voice questions from the configured alert chat with the AI assistant."""

    def __init__(
        self,
        alert_service: TelegramAlertService,
        chat_service: ChatService,
        tts_service: TtsService,
        get_diagnosis: Callable[[], dict[str, Any] | None],
    ) -> None:
        self.alert_service = alert_service
        self.chat_service = chat_service
        self.tts_service = tts_service
        self.get_diagnosis = get_diagnosis
        self.offset: int | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._webhook_cleared_for: str | None = None
        self._histories: dict[str, deque] = {}
        self._online: bool | None = None
        self._backoff = BACKOFF_START_S

    # ── Lifecycle ────────────────────────────────────────────────────────────

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="telegram-chat", daemon=True)
        self._thread.start()
        logger.info("Telegram chat bot started (long polling).")

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1)
        self._thread = None

    def _run(self) -> None:
        while not self._stop.is_set():
            wait = self._loop_once()
            if wait:
                self._stop.wait(wait)

    def _loop_once(self) -> float:
        """One polling round with error handling; returns the seconds to wait before the next round."""
        if not self._token() or not self._chat_id():
            return NO_TOKEN_SLEEP_S
        try:
            self.poll_once(POLL_TIMEOUT_S)
        except (requests.RequestException, TelegramApiError) as exc:
            if self._online is not False:
                logger.warning("Telegram chat polling offline (%s); retrying.", self._redact(str(exc)))
            self._online = False
            wait = self._backoff
            self._backoff = min(self._backoff * 2, BACKOFF_MAX_S)
            return wait
        except Exception as exc:  # noqa: BLE001 - the polling thread must never die
            logger.warning("Telegram chat polling error (%s: %s).", type(exc).__name__, self._redact(str(exc)))
            return BACKOFF_START_S
        if self._online is not True:
            logger.info("Telegram chat polling online.")
        self._online = True
        self._backoff = BACKOFF_START_S
        return 0

    # ── Polling ──────────────────────────────────────────────────────────────

    def _token(self) -> str:
        return str(self.alert_service.config.get("bot_token", "") or "").strip()

    def _chat_id(self) -> str:
        return str(self.alert_service.config.get("chat_id", "") or "").strip()

    def poll_once(self, timeout: int = POLL_TIMEOUT_S) -> int:
        """One getUpdates round; returns the number of updates handled and advances self.offset."""
        token = self._token()
        if not token:
            return 0
        if self._webhook_cleared_for != token:
            self._api(token, "deleteWebhook", json={"drop_pending_updates": False}, timeout=10)
            self._webhook_cleared_for = token
            self.offset = None  # a new bot token has its own update ids

        payload: dict[str, Any] = {"timeout": timeout, "allowed_updates": ["message"]}
        if self.offset is not None:
            payload["offset"] = self.offset
        try:
            updates = self._api(token, "getUpdates", json=payload, timeout=timeout + HTTP_EXTRA_TIMEOUT_S)
        except TelegramApiError:
            self._webhook_cleared_for = None  # 409 while a webhook is set: delete it again next round
            raise

        handled = 0
        for update in updates or []:
            self.offset = int(update.get("update_id", 0)) + 1
            try:
                self.handle_update(update)
            except Exception as exc:  # noqa: BLE001 - one bad update must not stop the bot
                logger.warning("Telegram chat reply failed (%s: %s).", type(exc).__name__, self._redact(str(exc)))
            handled += 1
        return handled

    # ── Message handling ─────────────────────────────────────────────────────

    def handle_update(self, update: dict[str, Any]) -> dict[str, Any]:
        message = update.get("message")
        if not isinstance(message, dict):
            return {"handled": False, "reason": "no_message"}
        chat_id = str((message.get("chat") or {}).get("id", ""))
        if not chat_id or chat_id != self._chat_id():
            logger.info("Ignoring Telegram message from unauthorized chat id %s.", chat_id)
            return {"handled": False, "reason": "unauthorized"}
        if time.time() - float(message.get("date") or 0) > STALE_AFTER_S:
            return {"handled": False, "reason": "stale"}

        message_id = message.get("message_id")
        text = (message.get("text") or "").strip()
        if text:
            command = text.split()[0].split("@")[0].lower()
            if command in ("/start", "/help"):
                self._send_message(chat_id, KM_WELCOME, message_id)
                return {"handled": True, "kind": "welcome"}
            self._handle_text(chat_id, message_id, text)
            return {"handled": True, "kind": "text"}

        media = message.get("voice") or message.get("audio")
        if isinstance(media, dict):
            if int(media.get("duration") or 0) > MAX_VOICE_SECONDS or int(media.get("file_size") or 0) > MAX_VOICE_BYTES:
                self._send_message(chat_id, KM_TOO_LONG, message_id)
                return {"handled": True, "kind": "too_long"}
            self._handle_voice(chat_id, message_id, media["file_id"])
            return {"handled": True, "kind": "voice"}

        self._send_message(chat_id, KM_UNSUPPORTED, message_id)
        return {"handled": True, "kind": "unsupported"}

    def _history(self, chat_id: str) -> deque:
        return self._histories.setdefault(chat_id, deque(maxlen=HISTORY_TURNS))

    def _handle_text(self, chat_id: str, message_id: int | None, text: str) -> None:
        self._send_chat_action(chat_id, "typing")
        history = self._history(chat_id)
        result = self.chat_service.text_chat(
            text, history=list(history), language="auto", diagnosis=self.get_diagnosis(), speak=False
        )
        history.append({"role": "user", "content": text})
        history.append({"role": "assistant", "content": result["reply"]})
        self._reply(chat_id, message_id, result, transcript="")

    def _handle_voice(self, chat_id: str, message_id: int | None, file_id: str) -> None:
        self._send_chat_action(chat_id, "record_voice")
        try:
            audio = self._download_file(file_id)
            history = self._history(chat_id)
            result = self.chat_service.voice_chat(
                audio, filename="voice.ogg", history=list(history), language="auto",
                diagnosis=self.get_diagnosis(), speak=False,
            )
            transcript = result.get("transcript") or ""
            if transcript:
                history.append({"role": "user", "content": transcript})
                history.append({"role": "assistant", "content": result["reply"]})
            self._reply(chat_id, message_id, result, transcript=transcript)
        except Exception as exc:  # noqa: BLE001 - the farmer must always get an answer
            logger.warning("Telegram voice message failed (%s: %s).", type(exc).__name__, self._redact(str(exc)))
            self._send_message(chat_id, KM_VOICE_FAILED, message_id)

    def _reply(self, chat_id: str, message_id: int | None, result: dict[str, Any], transcript: str) -> None:
        parts = []
        if transcript:
            parts.append(f"🎤 {transcript}")
        if result.get("notice"):
            parts.append(result["notice"])
        parts.append(result["reply"])
        self._send_message(chat_id, "\n\n".join(parts), message_id)
        self._send_voice_reply(chat_id, result["reply"], result.get("language", "km"), message_id)

    # ── Telegram API ─────────────────────────────────────────────────────────

    def _api(self, token: str, method: str, timeout: float = 15, **kwargs: Any) -> Any:
        resp = requests.post(f"{API_BASE}/bot{token}/{method}", timeout=timeout, **kwargs)
        try:
            payload = resp.json()
        except ValueError:
            payload = {}
        if resp.status_code != 200 or not payload.get("ok"):
            raise TelegramApiError(f"{method} HTTP {resp.status_code}: {payload.get('description', 'error')}")
        return payload.get("result")

    def _send_message(self, chat_id: str, text: str, reply_to: int | None = None) -> None:
        body: dict[str, Any] = {"chat_id": chat_id, "text": text[:MAX_TEXT_CHARS]}
        if reply_to is not None:
            body["reply_to_message_id"] = reply_to
        self._api(self._token(), "sendMessage", json=body)

    def _send_chat_action(self, chat_id: str, action: str) -> None:
        try:
            self._api(self._token(), "sendChatAction", json={"chat_id": chat_id, "action": action}, timeout=5)
        except (requests.RequestException, TelegramApiError) as exc:
            logger.info("Telegram chat action failed (%s).", self._redact(str(exc)))

    def _send_voice_reply(self, chat_id: str, text: str, language: str, reply_to: int | None = None) -> str:
        """sendVoice (OGG/Opus voice note), else sendAudio (mp3), else nothing; returns which one was sent."""
        try:
            mp3 = self.tts_service.synthesize(text, language)["path"]
        except TtsUnavailable:
            return "none"
        except Exception as exc:  # noqa: BLE001 - TTS must never break the text reply
            logger.warning("TTS error ignored (%s).", type(exc).__name__)
            return "none"

        data: dict[str, Any] = {"chat_id": chat_id}
        if reply_to is not None:
            data["reply_to_message_id"] = reply_to
        token = self._token()
        ogg = self.tts_service.to_telegram_voice(mp3)
        if ogg is not None:
            try:
                self._api(token, "sendVoice", data=data,
                          files={"voice": ("reply.ogg", ogg.read_bytes(), "audio/ogg")}, timeout=30)
                return "voice"
            except (requests.RequestException, TelegramApiError, OSError) as exc:
                logger.warning("Telegram sendVoice failed (%s); trying sendAudio.", self._redact(str(exc)))
        try:
            self._api(token, "sendAudio", data=data,
                      files={"audio": ("reply.mp3", mp3.read_bytes(), "audio/mpeg")}, timeout=30)
            return "audio"
        except (requests.RequestException, TelegramApiError, OSError) as exc:
            logger.warning("Telegram sendAudio failed (%s).", self._redact(str(exc)))
            return "none"

    def _download_file(self, file_id: str) -> bytes:
        token = self._token()
        info = self._api(token, "getFile", json={"file_id": file_id})
        resp = requests.get(f"{API_BASE}/file/bot{token}/{info['file_path']}", timeout=30)
        if resp.status_code != 200:
            raise TelegramApiError(f"file download HTTP {resp.status_code}")
        return resp.content

    def _redact(self, text: str) -> str:
        token = self._token()
        if token:
            text = text.replace(token, "***")
        return _TOKEN_URL_RE.sub("bot***", text)
