from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import FAKE_EN_REPLY, FAKE_KM_REPLY

from backend.chat_service import KM_EMPTY_TRANSCRIPT, KM_NOTICE, KM_VOICE_OFFLINE
from backend.knowledge_service import contains_khmer
from backend.tts_service import TtsService

WEBM_BYTES = b"\x1aE\xdf\xa3fake-webm-opus"


def _post_voice(chat_app, data=WEBM_BYTES, filename="question.webm", **form):
    return chat_app.client.post(
        "/api/ai/chat/voice",
        files={"file": (filename, data, "audio/webm")},
        data={"history": json.dumps([]), **form},
    )


# ── Voice chat ───────────────────────────────────────────────────────────────

def test_voice_chat_khmer(chat_app):
    chat_app.set_diagnosis("blast")
    resp = _post_voice(chat_app)
    assert resp.status_code == 200
    data = resp.json()
    asr_call = chat_app.ai.paths("/asr")[-1]
    filename, payload, mime = asr_call["files"]["file"]
    assert payload == WEBM_BYTES
    assert filename == "question.webm"
    assert mime == "audio/webm"
    assert asr_call["data"]["language"] == "auto"
    assert asr_call["timeout"] == 60
    assert data["transcript"] == chat_app.ai.asr_result["text"]
    assert data["transcript_language"] == "km"
    assert data["language"] == "km"
    assert data["reply"] == FAKE_KM_REPLY
    assert data["source"] == "llm"
    assert data["disease_id"] == "rice_blast"
    assert data["audio_url"].startswith("/api/ai/audio/")


def test_voice_chat_english_detection_gives_english_reply(chat_app):
    chat_app.ai.asr_result = {"text": "How do I treat blast?", "language": "en", "language_probability": 0.91, "duration_s": 1.8}
    data = _post_voice(chat_app).json()
    assert data["transcript_language"] == "en"
    assert data["language"] == "en"
    assert data["reply"] == FAKE_EN_REPLY
    assert data["disease_id"] == "rice_blast"


def test_voice_chat_offline_returns_khmer_offline_text_and_kb_fallback(chat_app):
    chat_app.set_diagnosis("tungro")
    chat_app.ai.mode = "offline"
    data = _post_voice(chat_app).json()
    entry = chat_app.service.kb.get("tungro")
    assert data["ai_online"] is False
    assert data["notice"] == KM_NOTICE
    assert data["source"] == "knowledge_base"
    assert data["reply"].startswith(KM_VOICE_OFFLINE)
    assert chat_app.service.kb.fallback_answer(entry, "km") in data["reply"]
    assert data["transcript"] == ""
    assert data["language"] == "km"


def test_voice_chat_empty_transcript_asks_to_retry(chat_app):
    chat_app.ai.asr_result = {"text": "  ", "language": "km", "language_probability": 0.5, "duration_s": 1.0}
    data = _post_voice(chat_app).json()
    assert data["reply"] == KM_EMPTY_TRANSCRIPT
    assert data["transcript"] == ""
    assert chat_app.ai.paths("/chat") == []


def test_voice_chat_empty_upload_is_400(chat_app):
    assert _post_voice(chat_app, data=b"").status_code == 400
    assert chat_app.ai.paths("/asr") == []


def test_voice_chat_too_large_is_413(chat_app):
    assert _post_voice(chat_app, data=b"\0" * (10 * 1024 * 1024 + 1)).status_code == 413


# ── TTS ──────────────────────────────────────────────────────────────────────

def test_tts_khmer_and_english_voices(chat_app):
    km = chat_app.client.post("/api/ai/tts", json={"text": "សួស្ដី កសិករ"})
    en = chat_app.client.post("/api/ai/tts", json={"text": "Hello farmer"})
    assert km.status_code == 200 and en.status_code == 200
    assert km.json()["voice"] == "km-KH-SreymomNeural" and km.json()["language"] == "km"
    assert en.json()["voice"] == "en-US-JennyNeural" and en.json()["language"] == "en"
    assert [voice for _, voice in chat_app.tts.edge_calls] == ["km-KH-SreymomNeural", "en-US-JennyNeural"]
    assert set(km.json()) == {"audio_url", "voice", "language", "cached"}


def test_tts_second_call_is_cached(chat_app):
    first = chat_app.client.post("/api/ai/tts", json={"text": "សួស្ដី កសិករ"}).json()
    second = chat_app.client.post("/api/ai/tts", json={"text": "សួស្ដី កសិករ"}).json()
    assert first["cached"] is False
    assert second["cached"] is True
    assert second["audio_url"] == first["audio_url"]
    assert len(chat_app.tts.edge_calls) == 1


def test_tts_cache_name_is_text_hash(chat_app):
    data = chat_app.client.post("/api/ai/tts", json={"text": "Hello farmer"}).json()
    expected = TtsService.cache_name("en-US-JennyNeural", "Hello farmer")
    assert data["audio_url"] == "/api/ai/audio/" + expected
    assert (chat_app.tts.audio_dir / expected).read_bytes() == b"ID3fake"


def test_tts_failure_without_cache_is_503_khmer(chat_app):
    chat_app.tts.edge_fail = True
    resp = chat_app.client.post("/api/ai/tts", json={"text": "សួស្ដី"})
    assert resp.status_code == 503
    assert contains_khmer(resp.json()["detail"])
    assert list(chat_app.tts.audio_dir.iterdir()) == []  # temp file cleaned up


def test_tts_blank_text_is_400(chat_app):
    assert chat_app.client.post("/api/ai/tts", json={"text": " "}).status_code == 400


def test_audio_url_is_downloadable(chat_app):
    url = chat_app.client.post("/api/ai/tts", json={"text": "សួស្ដី កសិករ"}).json()["audio_url"]
    resp = chat_app.client.get(url)
    assert resp.status_code == 200
    assert resp.content == b"ID3fake"


def test_to_telegram_voice_returns_ogg(fake_tts):
    service = TtsService()
    mp3 = service.synthesize("សួស្ដី", "km")["path"]
    ogg = service.to_telegram_voice(mp3)
    assert ogg is not None and ogg.suffix == ".ogg"
    assert ogg.read_bytes() == b"OggS"
    args = fake_tts.ffmpeg_calls[0]
    assert args[0] == "/fake/ffmpeg"
    assert args[args.index("-c:a") + 1] == "libopus"
    assert service.to_telegram_voice(mp3) == ogg  # cached, no second conversion
    assert len(fake_tts.ffmpeg_calls) == 1


def test_to_telegram_voice_returns_none_when_ffmpeg_fails(fake_tts):
    fake_tts.ffmpeg_fail = True
    service = TtsService()
    mp3 = service.synthesize("Hello", "en")["path"]
    assert service.to_telegram_voice(mp3) is None
    assert not mp3.with_suffix(".ogg").exists()


# ── TTS retries (edge-tts rate limits bursts with HTTP 429) ──────────────────
def test_tts_retries_transient_failure(chat_app):
    chat_app.tts.edge_fail_times = 2
    resp = chat_app.client.post("/api/ai/tts", json={"text": "សួស្ដី"})
    assert resp.status_code == 200
    assert len(chat_app.tts.edge_calls) == 3
    name = resp.json()["audio_url"].rsplit("/", 1)[-1]
    assert (chat_app.tts.audio_dir / name).exists()
    assert list(chat_app.tts.audio_dir.glob("*.tmp")) == []


def test_tts_failure_retries_three_times(chat_app):
    chat_app.tts.edge_fail = True
    assert chat_app.client.post("/api/ai/tts", json={"text": "សួស្ដី"}).status_code == 503
    assert len(chat_app.tts.edge_calls) == 3


def test_tts_does_not_retry_timeout(chat_app):
    chat_app.tts.edge_fail = True
    chat_app.tts.edge_exc = TimeoutError()
    assert chat_app.client.post("/api/ai/tts", json={"text": "សួស្ដី"}).status_code == 503
    assert len(chat_app.tts.edge_calls) == 1


def test_tts_interrupt_leaves_no_temp_file(fake_tts):
    def interrupted(self, text, voice, out_path):
        Path(out_path).write_bytes(b"ID3partial")
        raise KeyboardInterrupt()

    import backend.tts_service as tts_mod
    original = tts_mod.TtsService._edge_save
    tts_mod.TtsService._edge_save = interrupted
    try:
        with pytest.raises(KeyboardInterrupt):
            TtsService().synthesize("សួស្ដី", "km")
    finally:
        tts_mod.TtsService._edge_save = original
    assert list(fake_tts.audio_dir.iterdir()) == []


def test_voice_chat_tts_recovers_after_429(chat_app):
    chat_app.tts.edge_fail_times = 1
    data = _post_voice(chat_app).json()
    assert data["audio_url"].startswith("/api/ai/audio/")


def test_voice_transcript_spaces_are_removed_and_voice_note_sent(chat_app):
    from backend.chat_service import KM_VOICE_NOTE
    from backend.knowledge_service import normalize_khmer_spacing

    reported = "តើ ខ្ញុំ ត្រូវ ធ្វើ ដូច បណ្ដិច ដើម្បីឱ្យ ដំណាំ របស់ ខ្ញុំ មាន ភាពល្អ ប្រសើរ ឡើងវិញ"
    chat_app.ai.asr_result = {"text": reported, "language": "km", "language_probability": 0.95, "duration_s": 4.0}
    chat_app.set_diagnosis("bacterial_leaf_blight", 0.74)
    data = _post_voice(chat_app).json()
    expected = normalize_khmer_spacing(reported)
    assert " " not in expected
    assert data["transcript"] == expected
    assert data["disease_id"] == "bacterial_leaf_blight"
    call = chat_app.ai.paths("/chat")[-1]["json"]
    assert call["messages"][-1] == {"role": "user", "content": expected}
    system = call["messages"][0]["content"]
    assert KM_VOICE_NOTE in system
    assert chat_app.service.kb.get("bacterial_leaf_blight")["treatment_steps_kh"][0] in system
    assert call["max_new_tokens"] == 512


def test_typed_question_has_no_voice_note(chat_app):
    from backend.chat_service import KM_VOICE_NOTE
    chat_app.client.post("/api/ai/chat", json={"message": "តើខ្ញុំគួរធ្វើអ្វី?"})
    assert KM_VOICE_NOTE not in chat_app.ai.paths("/chat")[-1]["json"]["messages"][0]["content"]
