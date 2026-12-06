"""Two-way Telegram chat: fake Telegram Bot API (requests layer) + mocked Colab AI server and TTS."""

from __future__ import annotations

import logging
import time
from types import SimpleNamespace

import pytest
import requests

from conftest import FAKE_EN_REPLY, FAKE_KM_REPLY, FakeResponse, make_diagnosis

TOKEN = "123456789:AAFakeTokenForTests_abc-XYZ"
CHAT_ID = "4242"
FILE_PATH = "voice/file_7.oga"
VOICE_BYTES = b"OggS\x00\x02fake-opus-voice"


class FakeTelegram:
    """Serves canned Bot API responses for https://api.telegram.org/bot<TOKEN>/<method> and file downloads."""

    def __init__(self):
        self.calls: list[dict] = []
        self.updates: list[list[dict]] = []
        self.offline = False
        self.fail_methods: set[str] = set()
        self.download_status = 200

    def methods(self) -> list[str]:
        return [c["method"] for c in self.calls]

    def sent(self, method: str) -> list[dict]:
        return [c for c in self.calls if c["method"] == method]

    def post(self, url, json=None, data=None, files=None, timeout=None):
        prefix = f"https://api.telegram.org/bot{TOKEN}/"
        assert url.startswith(prefix), "unexpected Telegram URL"
        method = url[len(prefix):]
        self.calls.append({"method": method, "json": json, "data": data, "files": files, "timeout": timeout})
        if self.offline:
            raise requests.ConnectionError(
                f"HTTPSConnectionPool(host='api.telegram.org', port=443): Max retries exceeded with url: /bot{TOKEN}/{method}"
            )
        if method in self.fail_methods:
            return FakeResponse(400, {"ok": False, "description": "Bad Request: VOICE_MESSAGES_FORBIDDEN"})
        if method == "getUpdates":
            return FakeResponse(200, {"ok": True, "result": self.updates.pop(0) if self.updates else []})
        if method == "getFile":
            return FakeResponse(200, {"ok": True, "result": {"file_id": json["file_id"], "file_path": FILE_PATH}})
        return FakeResponse(200, {"ok": True, "result": True})

    def get(self, url, timeout=None):
        assert url == f"https://api.telegram.org/file/bot{TOKEN}/{FILE_PATH}"
        self.calls.append({"method": "download", "url": url, "timeout": timeout})
        resp = FakeResponse(self.download_status, {})
        resp.content = VOICE_BYTES
        return resp


@pytest.fixture
def fake_tg(monkeypatch):
    import backend.telegram_chat_service as mod

    server = FakeTelegram()
    monkeypatch.setattr(mod, "requests", SimpleNamespace(
        get=server.get,
        post=server.post,
        RequestException=requests.RequestException,
        ConnectionError=requests.ConnectionError,
        Timeout=requests.Timeout,
    ))
    return server


@pytest.fixture
def bot(tg_service, fake_ai, fake_tts, fake_tg):
    from backend.ai_client_service import AiClient
    from backend.chat_service import ChatService
    from backend.knowledge_service import KnowledgeService
    from backend.telegram_chat_service import TelegramChatBot
    from backend.tts_service import TtsService

    tg_service.config.update({"bot_token": TOKEN, "chat_id": CHAT_ID})
    tts = TtsService()
    state = SimpleNamespace(diagnosis=make_diagnosis("blast"))
    chat_bot = TelegramChatBot(tg_service, ChatService(AiClient(), tts, KnowledgeService()), tts, lambda: state.diagnosis)
    return SimpleNamespace(bot=chat_bot, tg=fake_tg, ai=fake_ai, tts=fake_tts, state=state)


def _update(update_id=1, chat_id=CHAT_ID, age_s=5, **content):
    return {
        "update_id": update_id,
        "message": {
            "message_id": 100 + update_id,
            "date": int(time.time()) - age_s,
            "chat": {"id": int(chat_id), "type": "private"},
            **content,
        },
    }


def _voice(duration=4, file_size=20_000):
    return {"file_id": "VOICE_FILE_ID", "duration": duration, "mime_type": "audio/ogg", "file_size": file_size}


def test_khmer_text_gets_text_and_voice_note(bot):
    result = bot.bot.handle_update(_update(text="តើខ្ញុំគួរធ្វើអ្វី?"))

    assert result == {"handled": True, "kind": "text"}
    message = bot.tg.sent("sendMessage")[-1]["json"]
    assert message["text"] == FAKE_KM_REPLY
    assert message["chat_id"] == CHAT_ID
    assert message["reply_to_message_id"] == 101
    assert "parse_mode" not in message
    voice = bot.tg.sent("sendVoice")[-1]
    assert voice["files"]["voice"] == ("reply.ogg", b"OggS", "audio/ogg")
    assert voice["data"]["reply_to_message_id"] == 101
    assert bot.tg.sent("sendAudio") == []
    assert bot.tg.sent("sendChatAction")[0]["json"]["action"] == "typing"
    assert bot.tts.edge_calls[-1] == (FAKE_KM_REPLY, "km-KH-SreymomNeural")
    # grounded on the current diagnosis (blast) with Khmer facts
    system = bot.ai.paths("/chat")[-1]["json"]["messages"][0]["content"]
    assert "Answer ONLY in Khmer" in system


def test_english_text_gets_english_reply(bot):
    bot.bot.handle_update(_update(text="What should I spray for blast?"))

    assert bot.tg.sent("sendMessage")[-1]["json"]["text"] == FAKE_EN_REPLY
    assert bot.tts.edge_calls[-1] == (FAKE_EN_REPLY, "en-US-JennyNeural")
    assert bot.tg.sent("sendVoice")


def test_voice_note_is_transcribed_and_answered(bot):
    result = bot.bot.handle_update(_update(voice=_voice()))

    assert result == {"handled": True, "kind": "voice"}
    assert bot.tg.sent("getFile")[0]["json"] == {"file_id": "VOICE_FILE_ID"}
    assert "download" in bot.tg.methods()
    filename, payload, _mime = bot.ai.paths("/asr")[-1]["files"]["file"]
    assert filename == "voice.ogg"
    assert payload == VOICE_BYTES
    text = bot.tg.sent("sendMessage")[-1]["json"]["text"]
    assert text.startswith("🎤 តើខ្ញុំគួរធ្វើអ្វី?\n\n")
    assert text.endswith(FAKE_KM_REPLY)
    assert bot.tg.sent("sendChatAction")[0]["json"]["action"] == "record_voice"
    assert bot.tg.methods().index("sendMessage") < bot.tg.methods().index("sendVoice")


def test_failed_voice_download_gets_khmer_retry_message(bot, caplog):
    from backend.telegram_chat_service import KM_VOICE_FAILED
    caplog.set_level(logging.INFO, logger="uvicorn.error.fieldecho")
    bot.tg.download_status = 502
    result = bot.bot.handle_update(_update(voice=_voice()))
    assert result == {"handled": True, "kind": "voice"}
    assert bot.ai.paths("/asr") == []
    message = bot.tg.sent("sendMessage")[-1]["json"]
    assert message["text"] == KM_VOICE_FAILED
    assert message["reply_to_message_id"] == 101
    assert bot.tg.sent("sendVoice") == []
    assert "voice message failed" in caplog.text
    assert TOKEN not in caplog.text


def test_history_is_kept_per_chat(bot):
    bot.bot.handle_update(_update(1, text="តើខ្ញុំគួរធ្វើអ្វី?"))
    bot.bot.handle_update(_update(2, text="ហើយថ្នាំអ្វី?"))

    messages = bot.ai.paths("/chat")[-1]["json"]["messages"]
    assert [m["role"] for m in messages[1:]] == ["user", "assistant", "user"]
    assert messages[2]["content"] == FAKE_KM_REPLY


def test_ai_offline_text_starts_with_notice_and_kb_fallback(bot):
    from backend.chat_service import KM_NOTICE
    from backend.knowledge_service import KnowledgeService

    bot.ai.mode = "offline"
    bot.bot.handle_update(_update(text="តើខ្ញុំគួរធ្វើអ្វី?"))

    text = bot.tg.sent("sendMessage")[-1]["json"]["text"]
    kb = KnowledgeService()
    fallback = kb.fallback_answer(kb.entry_for_label("blast"), "km", False)
    assert text.startswith(KM_NOTICE)
    assert fallback in text
    assert bot.tg.sent("sendVoice")


def test_ffmpeg_failure_falls_back_to_send_audio(bot):
    bot.tts.ffmpeg_fail = True
    bot.bot.handle_update(_update(text="តើខ្ញុំគួរធ្វើអ្វី?"))

    assert bot.tg.sent("sendVoice") == []
    audio = bot.tg.sent("sendAudio")[-1]
    assert audio["files"]["audio"] == ("reply.mp3", b"ID3fake", "audio/mpeg")


def test_send_voice_rejected_falls_back_to_send_audio(bot):
    bot.tg.fail_methods.add("sendVoice")
    bot.bot.handle_update(_update(text="តើខ្ញុំគួរធ្វើអ្វី?"))

    assert bot.tg.sent("sendVoice")
    assert bot.tg.sent("sendAudio")


def test_tts_failure_sends_text_only(bot):
    bot.tts.edge_fail = True
    bot.bot.handle_update(_update(text="តើខ្ញុំគួរធ្វើអ្វី?"))

    assert bot.tg.sent("sendMessage")
    assert bot.tg.sent("sendVoice") == [] and bot.tg.sent("sendAudio") == []


def test_unauthorized_chat_is_ignored(bot):
    result = bot.bot.handle_update(_update(chat_id="999", text="តើខ្ញុំគួរធ្វើអ្វី?"))

    assert result == {"handled": False, "reason": "unauthorized"}
    assert bot.tg.calls == []
    assert bot.ai.calls == []


def test_stale_message_is_ignored(bot):
    result = bot.bot.handle_update(_update(age_s=601, text="តើខ្ញុំគួរធ្វើអ្វី?"))

    assert result == {"handled": False, "reason": "stale"}
    assert bot.tg.calls == []


@pytest.mark.parametrize("command", ["/start", "/help", "/start@FieldEchoBot"])
def test_start_and_help_send_khmer_welcome(bot, command):
    from backend.telegram_chat_service import KM_WELCOME

    result = bot.bot.handle_update(_update(text=command))

    assert result == {"handled": True, "kind": "welcome"}
    assert bot.tg.sent("sendMessage")[-1]["json"]["text"] == KM_WELCOME
    assert bot.ai.calls == []


@pytest.mark.parametrize("content", [
    {"sticker": {"file_id": "STK", "emoji": "🌾"}},
    {"photo": [{"file_id": "PH", "width": 90, "height": 90}]},
])
def test_unsupported_message_types_get_khmer_hint(bot, content):
    from backend.telegram_chat_service import KM_UNSUPPORTED

    result = bot.bot.handle_update(_update(**content))

    assert result == {"handled": True, "kind": "unsupported"}
    assert bot.tg.sent("sendMessage")[-1]["json"]["text"] == KM_UNSUPPORTED
    assert bot.ai.calls == []


@pytest.mark.parametrize("voice", [_voice(duration=121), _voice(file_size=21 * 1024 * 1024)])
def test_too_long_voice_is_rejected_without_asr(bot, voice):
    from backend.telegram_chat_service import KM_TOO_LONG

    result = bot.bot.handle_update(_update(voice=voice))

    assert result == {"handled": True, "kind": "too_long"}
    assert bot.tg.sent("sendMessage")[-1]["json"]["text"] == KM_TOO_LONG
    assert bot.tg.sent("getFile") == []
    assert bot.ai.paths("/asr") == []


def test_audio_file_is_handled_like_voice(bot):
    bot.bot.handle_update(_update(audio={"file_id": "AUDIO_ID", "duration": 10, "file_size": 50_000}))

    assert bot.ai.paths("/asr")[-1]["files"]["file"][1] == VOICE_BYTES
    assert bot.tg.sent("sendVoice")


def test_poll_once_advances_offset_and_deletes_webhook_once(bot):
    bot.tg.updates = [
        [_update(7, text="/start"), _update(8, chat_id="999", text="hi")],
        [_update(9, text="/help")],
    ]

    assert bot.bot.poll_once(timeout=25) == 2
    assert bot.bot.offset == 9
    assert bot.bot.poll_once(timeout=25) == 1
    assert bot.bot.offset == 10

    assert bot.tg.methods().count("deleteWebhook") == 1
    polls = bot.tg.sent("getUpdates")
    assert polls[0]["json"] == {"timeout": 25, "allowed_updates": ["message"]}
    assert polls[0]["timeout"] == 35
    assert polls[1]["json"]["offset"] == 9
    assert polls[1]["json"]["allowed_updates"] == ["message"]


def test_network_error_backs_off_and_never_logs_token(bot, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error.fieldecho")
    bot.tg.offline = True

    waits = [bot.bot._loop_once() for _ in range(4)]

    assert waits == [5, 10, 20, 30]
    assert any("offline" in r.getMessage() for r in caplog.records)
    assert "bot***" in caplog.text
    assert TOKEN not in caplog.text
    assert all(TOKEN not in r.getMessage() for r in caplog.records)

    bot.tg.offline = False
    assert bot.bot._loop_once() == 0
    assert bot.bot._backoff == 5


def test_reply_failure_is_logged_without_token(bot, caplog):
    caplog.set_level(logging.INFO, logger="uvicorn.error.fieldecho")
    bot.tg.updates = [[_update(3, text="តើខ្ញុំគួរធ្វើអ្វី?")]]
    bot.tg.fail_methods.add("sendMessage")

    assert bot.bot.poll_once() == 1
    assert bot.bot.offset == 4
    assert "reply failed" in caplog.text
    assert TOKEN not in caplog.text


def test_redact_hides_token():
    from backend.telegram_chat_service import TelegramChatBot

    bot = TelegramChatBot(SimpleNamespace(config={"bot_token": TOKEN, "chat_id": CHAT_ID}), None, None, lambda: None)
    assert bot._redact(f"url: /bot{TOKEN}/getUpdates and {TOKEN}") == "url: /bot***/getUpdates and ***"
    assert bot._redact("url: /bot42:Other_Token-9/getMe") == "url: /bot***/getMe"


def test_no_token_sleeps_without_network(bot):
    bot.bot.alert_service.config["bot_token"] = ""

    assert bot.bot._loop_once() == 5
    assert bot.tg.calls == []


def test_lifespan_does_not_start_bot_when_chat_disabled(monkeypatch):
    from fastapi.testclient import TestClient

    import backend.app

    started = []
    monkeypatch.setattr(backend.app.telegram_service, "chat_enabled", False)
    monkeypatch.setattr(backend.app.telegram_chat_bot, "start", lambda: started.append(True))
    with TestClient(backend.app.app) as client:
        assert client.get("/api/health").status_code == 200
        assert started == []
    assert not backend.app.telegram_chat_bot.running


def test_lifespan_starts_and_stops_bot_when_chat_enabled(monkeypatch):
    from fastapi.testclient import TestClient

    import backend.app

    events = []
    monkeypatch.setattr(backend.app.telegram_service, "chat_enabled", True)
    monkeypatch.setattr(backend.app.telegram_chat_bot, "start", lambda: events.append("start"))
    monkeypatch.setattr(backend.app.telegram_chat_bot, "stop", lambda: events.append("stop"))
    with TestClient(backend.app.app):
        assert events == ["start"]
    assert events == ["start", "stop"]


def test_khmer_greeting_gets_helpful_reply_without_llm(bot):
    from backend.knowledge_service import KnowledgeService
    bot.bot.handle_update(_update(text="ជំរាបសួរ"))
    text = bot.tg.sent("sendMessage")[-1]["json"]["text"]
    assert KnowledgeService().get("rice_blast")["disease_name_kh"] in text
    assert not text.startswith("ជំរាបសួរ:")
    assert bot.ai.paths("/chat") == []
    assert bot.tg.sent("sendVoice")
