from __future__ import annotations

import logging

import pytest

from conftest import FAKE_EN_REPLY, FAKE_KM_REPLY, TEST_SECRET

from backend.ai_client_service import trim_to_last_sentence
from backend.chat_service import EN_NOTICE, KM_ANSWER_RULES, KM_NOTICE, KM_SYSTEM_PROMPT, KM_THANKS_REPLY
from backend.knowledge_service import contains_khmer

KM_QUESTION = "តើខ្ញុំគួរធ្វើអ្វី?"
EN_QUESTION = "What should I do now?"


def _system_prompt(chat_app) -> str:
    messages = chat_app.ai.paths("/chat")[-1]["json"]["messages"]
    assert messages[0]["role"] == "system"
    return messages[0]["content"]


def test_khmer_question_gets_khmer_llm_reply_grounded_on_diagnosis(chat_app):
    chat_app.set_diagnosis("blast")
    resp = chat_app.client.post("/api/ai/chat", json={"message": KM_QUESTION})
    assert resp.status_code == 200
    data = resp.json()
    assert data["language"] == "km"
    assert data["source"] == "llm"
    assert data["ai_online"] is True
    assert data["notice"] is None
    assert data["reply"] == FAKE_KM_REPLY
    assert data["disease_id"] == "rice_blast"
    assert contains_khmer(data["disease_name"])
    assert data["grounded_sources"]
    assert data["audio_url"].startswith("/api/ai/audio/")

    entry = chat_app.service.kb.get("rice_blast")
    system = _system_prompt(chat_app)
    assert KM_SYSTEM_PROMPT in system
    assert "Answer ONLY in Khmer" in system
    assert entry["symptoms_kh"] in system
    assert entry["treatment_steps_kh"][0] in system
    call = chat_app.ai.paths("/chat")[-1]
    assert call["json"]["messages"][-1] == {"role": "user", "content": KM_QUESTION}
    assert call["json"]["max_new_tokens"] == 512
    assert call["headers"]["X-FieldEcho-Secret"] == TEST_SECRET


def test_english_question_gets_english_reply_with_english_facts(chat_app):
    chat_app.set_diagnosis("blast")
    data = chat_app.client.post("/api/ai/chat", json={"message": EN_QUESTION}).json()
    assert data["language"] == "en"
    assert data["source"] == "llm"
    assert data["reply"] == FAKE_EN_REPLY
    assert data["disease_name"] == chat_app.service.kb.get("rice_blast")["disease_name_en"]

    entry = chat_app.service.kb.get("rice_blast")
    system = _system_prompt(chat_app)
    assert "Answer in English" in system
    assert entry["symptoms"] in system
    assert entry["symptoms_kh"] not in system


def test_history_is_limited_to_last_six_turns(chat_app):
    history = [{"role": "user" if i % 2 == 0 else "assistant", "content": f"turn {i}"} for i in range(10)]
    chat_app.client.post("/api/ai/chat", json={"message": KM_QUESTION, "history": history})
    messages = chat_app.ai.paths("/chat")[-1]["json"]["messages"]
    assert [m["content"] for m in messages[1:-1]] == [f"turn {i}" for i in range(4, 10)]


def test_wrong_language_llm_reply_falls_back_to_kb(chat_app):
    chat_app.set_diagnosis("blast")
    chat_app.ai.chat_reply = "Sorry, I can only answer in English."
    data = chat_app.client.post("/api/ai/chat", json={"message": KM_QUESTION}).json()
    entry = chat_app.service.kb.get("rice_blast")
    assert data["source"] == "knowledge_base"
    assert data["ai_online"] is True
    assert data["notice"] is None
    assert data["reply"] == chat_app.service.kb.fallback_answer(entry, "km")


def test_khmer_keyword_grounds_on_named_disease(chat_app):
    chat_app.set_diagnosis("blast")
    data = chat_app.client.post("/api/ai/chat", json={"message": "តើជំងឺទុងហ្គ្រោការពារយ៉ាងដូចម្តេច?"}).json()
    assert data["disease_id"] == "tungro"
    tungro = chat_app.service.kb.get("tungro")
    assert tungro["symptoms_kh"] in _system_prompt(chat_app)


@pytest.mark.parametrize(
    "question, language",
    [("Is my rice plant healthy?", "en"), ("តើស្លឹកស្រូវរបស់ខ្ញុំមានសុខភាពល្អទេ?", "km")],
)
def test_healthy_question_after_disease_scan_grounds_on_diagnosis(chat_app, question, language):
    chat_app.set_diagnosis("blast", confidence=0.90)
    blast = chat_app.service.kb.get("rice_blast")
    online = chat_app.client.post("/api/ai/chat", json={"message": question}).json()
    assert online["source"] == "llm"
    assert online["disease_id"] == "rice_blast"
    symptoms_key = "symptoms_kh" if language == "km" else "symptoms"
    assert blast[symptoms_key] in _system_prompt(chat_app)
    healthy = chat_app.service.kb.get("healthy_leaf")
    assert healthy[symptoms_key] not in _system_prompt(chat_app)
    chat_app.ai.mode = "offline"
    offline = chat_app.client.post("/api/ai/chat", json={"message": question}).json()
    assert offline["source"] == "knowledge_base"
    assert offline["disease_id"] == "rice_blast"
    assert offline["reply"] == chat_app.service.kb.fallback_answer(blast, language)


def test_healthy_question_without_scan_uses_healthy_entry(chat_app):
    data = chat_app.client.post("/api/ai/chat", json={"message": "What does a healthy leaf look like?"}).json()
    assert data["disease_id"] == "healthy_leaf"


def test_too_long_message_is_400_with_khmer_detail(chat_app):
    resp = chat_app.client.post("/api/ai/chat", json={"message": "ក" * 1001})
    assert resp.status_code == 400
    assert contains_khmer(resp.json()["detail"])
    assert chat_app.ai.paths("/chat") == []
    assert chat_app.client.post("/api/ai/chat", json={"message": "ក" * 1000}).status_code == 200


def test_history_turn_content_is_truncated(chat_app):
    history = [{"role": "user", "content": "x" * 5000}]
    chat_app.client.post("/api/ai/chat", json={"message": KM_QUESTION, "history": history})
    messages = chat_app.ai.paths("/chat")[-1]["json"]["messages"]
    assert messages[1]["content"] == "x" * 1000


def test_offline_returns_khmer_kb_fallback_and_caches_offline(chat_app, caplog):
    caplog.set_level(logging.DEBUG)
    chat_app.set_diagnosis("blast")
    chat_app.ai.mode = "offline"
    resp = chat_app.client.post("/api/ai/chat", json={"message": KM_QUESTION})
    assert resp.status_code == 200
    data = resp.json()
    entry = chat_app.service.kb.get("rice_blast")
    assert data["ai_online"] is False
    assert data["source"] == "knowledge_base"
    assert data["notice"] == KM_NOTICE
    assert data["reply"] == chat_app.service.kb.fallback_answer(entry, "km")
    assert data["language"] == "km"

    calls_before = len(chat_app.ai.calls)
    again = chat_app.client.post("/api/ai/chat", json={"message": EN_QUESTION}).json()
    assert len(chat_app.ai.calls) == calls_before  # 20 s offline cache: no new request to Colab
    assert again["notice"] == EN_NOTICE
    assert again["reply"] == chat_app.service.kb.fallback_answer(entry, "en")
    assert TEST_SECRET not in caplog.text


def test_offline_without_diagnosis_returns_no_entry_text(chat_app):
    chat_app.ai.mode = "offline"
    data = chat_app.client.post("/api/ai/chat", json={"message": KM_QUESTION}).json()
    assert data["disease_id"] is None
    assert data["reply"] == chat_app.service.kb.fallback_answer(None, "km")


def test_unauthorized_is_offline_and_secret_never_leaks(chat_app, caplog):
    caplog.set_level(logging.DEBUG)
    chat_app.ai.mode = "unauthorized"
    chat = chat_app.client.post("/api/ai/chat", json={"message": KM_QUESTION})
    assert chat.status_code == 200
    assert chat.json()["ai_online"] is False
    health = chat_app.client.get("/api/ai/health")
    assert health.status_code == 200
    assert health.json()["detail"] == "unauthorized"
    assert health.json()["ai_online"] is False
    for text in (chat.text, health.text, caplog.text):
        assert TEST_SECRET not in text


def test_ai_health_online(chat_app):
    data = chat_app.client.get("/api/ai/health").json()
    assert data["ai_online"] is True
    assert data["server_configured"] is True
    assert data["detail"] is None
    assert data["asr"] == {"provider": "colab", "online": True}
    assert data["llm"] == {"provider": "colab", "online": True}
    assert data["tts"] == {"provider": "edge", "voice_km": "km-KH-SreymomNeural", "voice_en": "en-US-JennyNeural"}
    assert chat_app.ai.paths("/health")


def test_ai_health_offline_forces_probe(chat_app):
    chat_app.ai.mode = "offline"
    first = chat_app.client.get("/api/ai/health").json()
    second = chat_app.client.get("/api/ai/health").json()
    assert first["ai_online"] is False and first["detail"] == "unreachable"
    assert second["detail"] == "unreachable"
    assert len(chat_app.ai.paths("/health")) == 2
    assert first["asr"]["online"] is False and first["llm"]["online"] is False


def test_blank_message_is_400(chat_app):
    resp = chat_app.client.post("/api/ai/chat", json={"message": "   "})
    assert resp.status_code == 400
    assert "detail" in resp.json()


def test_speak_false_skips_tts(chat_app):
    data = chat_app.client.post("/api/ai/chat", json={"message": KM_QUESTION, "speak": False}).json()
    assert data["audio_url"] == ""
    assert chat_app.tts.edge_calls == []


def test_tts_failure_does_not_fail_chat(chat_app):
    chat_app.tts.edge_fail = True
    resp = chat_app.client.post("/api/ai/chat", json={"message": KM_QUESTION})
    assert resp.status_code == 200
    assert resp.json()["audio_url"] == ""
    assert resp.json()["reply"] == FAKE_KM_REPLY


def test_generic_leaf_words_keep_scanned_diagnosis(chat_app):
    chat_app.set_diagnosis("bacterial_leaf_blight", 0.74)
    data = chat_app.client.post("/api/ai/chat", json={"message": "តើដំបៅស្លឹកនេះធ្ងន់ធ្ងរទេ?"}).json()
    assert data["disease_id"] == "bacterial_leaf_blight"


# ── Answers cut at max_new_tokens ────────────────────────────────────────────
REPORTED_CUT_ANSWER = (
    "ជំងឺក្រៀមស្លឹកបាក់តេរី (Bacterial Leaf Blight) គឺជាជំងឺដែលអាចបណ្តាលឱ្យដំណាំរបស់អ្នកមានភាពល្អ ប្រសើរឡើងវិញ។ "
    "ដើម្បីឱ្យដំណាំរបស់អ្នកមានភាពល្អ ប្រសើរឡើងវិញ អ្នកអាចធ្វើដូចខាងក្រោម៖ "
    "1. បង្ហូរទឹកចេញឱ្យបានល្អ ក្នុងថ្នាលសំណាប និងស្រែ; ជៀសវាងក"
)


@pytest.mark.parametrize(
    "text, expected",
    [
        (REPORTED_CUT_ANSWER, REPORTED_CUT_ANSWER.split("។")[0] + "។"),
        ("ក ខ 1. ឃ", ""),
        ("សូមដកស្លឹកឈឺចេញ។ ២. បាញ់ថ្នាំ", "សូមដកស្លឹកឈឺចេញ។"),
        ("Drain the field. 2. Spray", "Drain the field."),
        ("Is it bad? Yes! Then", "Is it bad? Yes!"),
        ("", ""),
    ],
)
def test_trim_to_last_sentence(text, expected):
    assert trim_to_last_sentence(text) == expected


def test_reported_answer_trims_to_complete_sentence():
    assert trim_to_last_sentence(REPORTED_CUT_ANSWER).endswith("ប្រសើរឡើងវិញ។")


def test_length_cut_reply_is_trimmed(chat_app):
    chat_app.ai.chat_reply = "សូមដកស្លឹកឈឺចេញ។ ២. បាញ់ថ្នាំ"
    chat_app.ai.finish_reason = "length"
    data = chat_app.client.post("/api/ai/chat", json={"message": KM_QUESTION}).json()
    assert data["reply"] == "សូមដកស្លឹកឈឺចេញ។"
    assert data["source"] == "llm"


def test_length_cut_without_sentence_end_falls_back_to_kb(chat_app):
    chat_app.set_diagnosis("blast")
    chat_app.ai.chat_reply = "សូមដកស្លឹកឈឺចេញ និងបាញ់"
    chat_app.ai.finish_reason = "length"
    data = chat_app.client.post("/api/ai/chat", json={"message": KM_QUESTION}).json()
    assert data["source"] == "knowledge_base"
    assert data["ai_online"] is True
    assert data["reply"] == chat_app.service.kb.fallback_answer(chat_app.service.kb.get("rice_blast"), "km")


def test_stop_reply_is_not_trimmed(chat_app):
    chat_app.ai.chat_reply = "សូមដកស្លឹកឈឺចេញ។ ២. បាញ់ថ្នាំ"
    data = chat_app.client.post("/api/ai/chat", json={"message": KM_QUESTION}).json()
    assert data["reply"] == "សូមដកស្លឹកឈឺចេញ។ ២. បាញ់ថ្នាំ"


# ── Greetings and thanks ─────────────────────────────────────────────────────
def test_khmer_greeting_after_scan_is_helpful_and_skips_llm(chat_app):
    chat_app.set_diagnosis("bacterial_leaf_blight", 0.74)
    data = chat_app.client.post("/api/ai/chat", json={"message": "ជំរាបសួរ"}).json()
    blb = chat_app.service.kb.get("bacterial_leaf_blight")
    assert data["source"] == "smalltalk"
    assert data["language"] == "km"
    assert blb["disease_name_kh"] in data["reply"]
    assert "ជំរាបសួរ:" not in data["reply"]
    assert chat_app.ai.paths("/chat") == []
    assert data["audio_url"].startswith("/api/ai/audio/")
    assert data["notice"] is None


def test_english_hello_gets_english_greeting(chat_app):
    chat_app.set_diagnosis("blast")
    data = chat_app.client.post("/api/ai/chat", json={"message": "Hello!"}).json()
    assert data["source"] == "smalltalk"
    assert data["language"] == "en"
    assert chat_app.service.kb.get("rice_blast")["disease_name_en"] in data["reply"]
    assert chat_app.ai.paths("/chat") == []


def test_greeting_without_scan_asks_to_scan(chat_app):
    data = chat_app.client.post("/api/ai/chat", json={"message": "សួស្ដី បាទ"}).json()
    assert data["source"] == "smalltalk"
    assert "សូមស្កេនស្លឹកស្រូវ" in data["reply"]


def test_thanks_reply(chat_app):
    data = chat_app.client.post("/api/ai/chat", json={"message": "អរគុណច្រើន!"}).json()
    assert data["source"] == "smalltalk"
    assert data["reply"] == KM_THANKS_REPLY
    assert chat_app.ai.paths("/chat") == []


def test_greeting_plus_question_goes_to_llm(chat_app):
    data = chat_app.client.post("/api/ai/chat", json={"message": "ជំរាបសួរ តើខ្ញុំគួរធ្វើអ្វី?"}).json()
    assert data["source"] == "llm"


def test_greeting_offline_has_no_notice(chat_app):
    chat_app.ai.mode = "offline"
    chat_app.client.post("/api/ai/chat", json={"message": KM_QUESTION})  # caches the offline state
    data = chat_app.client.post("/api/ai/chat", json={"message": "ជំរាបសួរ"}).json()
    assert data["source"] == "smalltalk"
    assert data["notice"] is None
    assert data["ai_online"] is False


def test_prompt_forbids_echo_and_asks_for_numbered_steps(chat_app):
    chat_app.client.post("/api/ai/chat", json={"message": KM_QUESTION})
    system = _system_prompt(chat_app)
    assert KM_ANSWER_RULES in system
    for rule in ("Do not repeat the question.", "Do not ask the farmer questions.",
                 "2-3 numbered actions", "Never say that the disease improves", "complete sentence"):
        assert rule in system


def test_smalltalk_texts_are_prewarmed():
    from backend.chat_service import greeting_text, prewarm_texts
    from backend.knowledge_service import KnowledgeService
    kb = KnowledgeService()
    texts = prewarm_texts(kb)
    assert (KM_THANKS_REPLY, "km") in texts
    assert (greeting_text("km", kb.get("bacterial_leaf_blight"), False), "km") in texts
    assert (greeting_text("en", None, False), "en") in texts
