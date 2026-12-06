"""Khmer-first AI chat orchestration: language rule, KB grounding, Colab LLM/ASR, KB fallback and TTS."""

from __future__ import annotations

import argparse
import logging
import re
from pathlib import Path
from typing import Any

from backend.ai_client_service import AiClient, AiUnavailable
from backend.knowledge_service import KnowledgeService, contains_khmer, detect_language, normalize_khmer_spacing
from backend.tts_service import TtsService, TtsUnavailable

logger = logging.getLogger("uvicorn.error.fieldecho")

MAX_HISTORY_TURNS = 6
MAX_HISTORY_TURN_CHARS = 1000
MAX_NEW_TOKENS = 512  # Khmer costs about 1.1 tokens per character; the Colab server clamps to 512
HEALTHY_DISEASE_ID = "healthy_leaf"

KM_NOTICE = "AI កំពុងក្រៅបណ្ដាញ — ចម្លើយនេះមកពីមូលដ្ឋានចំណេះដឹង។"
EN_NOTICE = "AI is offline — this answer comes from the knowledge base."
KM_VOICE_OFFLINE = "សំឡេង AI កំពុងក្រៅបណ្ដាញ សូមវាយសំណួររបស់អ្នកជាអក្សរ។"
EN_VOICE_OFFLINE = "AI voice is offline, please type your question."
KM_EMPTY_TRANSCRIPT = "ខ្ញុំស្ដាប់មិនបានច្បាស់ទេ សូមនិយាយម្ដងទៀត។"
EN_EMPTY_TRANSCRIPT = "I could not hear that clearly, please try again."

# Khmer prompt text is machine-drafted, pending native-speaker review.
KM_ANSWER_RULES = (
    "Answer ONLY in Khmer. Answer the farmer's actual question directly, using only the facts below. "
    "For questions like \"what should I do\", \"how do I treat it\" or \"how can my crop get better\", "
    "give 2-3 numbered actions taken from the recommended actions. "
    "Do not repeat the question. Do not ask the farmer questions. "
    "Never say that the disease improves or helps the crop. "
    "Keep it short (under about 80 words) and end with a complete sentence. "
    "If the facts do not answer the question, advise the farmer to consult the local agriculture officer."
)
EN_ANSWER_RULES = (
    "Answer in English. Answer the farmer's actual question directly, using only the facts below. "
    "For questions like \"what should I do\", \"how do I treat it\" or \"how can my crop get better\", "
    "give 2-3 numbered actions taken from the recommended actions. "
    "Do not repeat the question. Do not ask the farmer questions. "
    "Never say that the disease improves or helps the crop. "
    "Keep it short (under about 80 words) and end with a complete sentence. "
    "If the facts do not answer the question, advise the farmer to consult the local agriculture officer."
)
KM_SYSTEM_PROMPT = (
    "អ្នកគឺជាជំនួយការកសិកម្ម FieldEcho សម្រាប់កសិករដាំស្រូវនៅកម្ពុជា។ "
    "សូមឆ្លើយសំណួររបស់កសិករដោយផ្ទាល់ ជាភាសាខ្មែរតែប៉ុណ្ណោះ ដោយប្រើតែព័ត៌មានខាងក្រោម។ "
    "បើកសិករសួរថាត្រូវធ្វើអ្វី ឬព្យាបាលយ៉ាងដូចម្ដេច សូមផ្ដល់វិធានការ ២ ទៅ ៣ ជាលេខរៀង ពីបញ្ជីវិធានការណែនាំ។ "
    "កុំនិយាយសំណួរឡើងវិញ ហើយកុំសួរកសិករវិញ។ កុំនិយាយថាជំងឺធ្វើឱ្យដំណាំប្រសើរឡើង។ "
    "សូមឆ្លើយខ្លីៗ ហើយបញ្ចប់ដោយប្រយោគពេញលេញ។ ប្រសិនបើព័ត៌មានមិនគ្រប់គ្រាន់ "
    "សូមណែនាំឱ្យពិគ្រោះជាមួយមន្ត្រីកសិកម្មមូលដ្ឋាន។\n"
    + KM_ANSWER_RULES
)
EN_SYSTEM_PROMPT = "You are the FieldEcho farming assistant for rice farmers in Cambodia. " + EN_ANSWER_RULES
KM_VOICE_NOTE = (
    "សំណួរនេះបានមកពីការស្គាល់សំឡេង ហើយអាចមានពាក្យខុសខ្លះ។ សូមយល់អត្ថន័យដែលកសិករចង់សួរ។ "
    "The question was transcribed from speech and may contain misrecognized words; "
    "answer the most likely intended question."
)
EN_VOICE_NOTE = (
    "The question was transcribed from speech and may contain misrecognized words; "
    "answer the most likely intended question."
)
KM_FACTS_HEADER = "ព័ត៌មាន៖"
EN_FACTS_HEADER = "Facts:"
KM_SCAN_LINE = "លទ្ធផលស្កេនចុងក្រោយ៖ {name} ({label}) ភាពជឿជាក់ {pct}"
EN_SCAN_LINE = "Last leaf scan: {name} ({label}), confidence {pct}"
KM_SCAN_UNCERTAIN = " — មិនទាន់ច្បាស់"
EN_SCAN_UNCERTAIN = " — not certain"

# ── Small talk (greetings and thanks get an instant reply without the LLM) ──
KM_GREETING_INTRO = "ជំរាបសួរ! ខ្ញុំជាជំនួយការ AI របស់ FieldEcho។ "
KM_GREETING_SCAN = "លទ្ធផលស្កេនចុងក្រោយ៖ {name}។ អ្នកអាចសួរខ្ញុំថា «តើខ្ញុំគួរព្យាបាលជំងឺនេះយ៉ាងដូចម្ដេច?»"
KM_GREETING_UNCERTAIN = "ការស្កេនចុងក្រោយមិនទាន់ច្បាស់ទេ។ សូមស្កេនស្លឹកម្ដងទៀត ឬសួរខ្ញុំអំពីជំងឺស្លឹកស្រូវ។"
KM_GREETING_NO_SCAN = "សូមស្កេនស្លឹកស្រូវ ឬសួរខ្ញុំអំពីជំងឺស្លឹកស្រូវ។"
EN_GREETING_INTRO = "Hello! I am the FieldEcho AI assistant. "
EN_GREETING_SCAN = "Last leaf scan: {name}. You can ask me \"How should I treat this disease?\""
EN_GREETING_UNCERTAIN = "The last scan is not certain. Please scan the leaf again or ask me about rice leaf diseases."
EN_GREETING_NO_SCAN = "Please scan a rice leaf or ask me about rice leaf diseases."
KM_THANKS_REPLY = "មិនអីទេ! បើមានសំណួរទៀតអំពីស្រូវរបស់អ្នក សូមសួរមកខ្ញុំ។"
EN_THANKS_REPLY = "You're welcome! Ask me anything else about your rice."
_SMALLTALK_STRIP_RE = re.compile(r"[\s\u200b.,!?។៕៖]+")
_POLITE_PARTICLES = ("បាទ", "ចាស", "ចា", "បង", "please")
_GREETINGS = {
    "ជំរាបសួរ", "ជម្រាបសួរ", "សួស្ដី", "សួស្តី", "ហេឡូ", "ហាយ",
    "hi", "hello", "hey", "hithere", "hellothere", "goodmorning", "goodafternoon", "goodevening",
}
_THANKS = {
    "អរគុណ", "សូមអរគុណ", "អរគុណច្រើន", "អរគុណណាស់",
    "thanks", "thankyou", "thx", "thankyouverymuch", "thanksalot",
}


def smalltalk_kind(message: str) -> str | None:
    """"greeting" / "thanks" when the whole message is one (plus polite particles), else None."""
    text = _SMALLTALK_STRIP_RE.sub("", (message or "").lower())
    stripped = True
    while text and stripped:
        stripped = False
        for particle in _POLITE_PARTICLES:
            if text.endswith(particle) and len(text) > len(particle):
                text = text[: -len(particle)]
                stripped = True
    if text in _GREETINGS:
        return "greeting"
    if text in _THANKS:
        return "thanks"
    return None


def _reply_matches_language(reply: str, language: str) -> bool:
    """km reply must contain Khmer; en reply must have more ASCII letters than Khmer characters."""
    if not reply.strip():
        return False
    if language == "km":
        return contains_khmer(reply)
    ascii_letters = sum(1 for ch in reply if ch.isascii() and ch.isalpha())
    khmer_chars = sum(1 for ch in reply if contains_khmer(ch))
    return ascii_letters > khmer_chars


def greeting_text(language: str, entry: dict[str, Any] | None, uncertain: bool) -> str:
    if language == "km":
        if entry is None:
            tail = KM_GREETING_NO_SCAN
        elif uncertain:
            tail = KM_GREETING_UNCERTAIN
        else:
            tail = KM_GREETING_SCAN.format(name=entry["disease_name_kh"])
        return KM_GREETING_INTRO + tail
    if entry is None:
        tail = EN_GREETING_NO_SCAN
    elif uncertain:
        tail = EN_GREETING_UNCERTAIN
    else:
        tail = EN_GREETING_SCAN.format(name=entry["disease_name_en"])
    return EN_GREETING_INTRO + tail


class ChatService:
    def __init__(self, ai: AiClient, tts: TtsService, kb: KnowledgeService) -> None:
        self.ai = ai
        self.tts = tts
        self.kb = kb

    # ── Public API ───────────────────────────────────────────────────────────

    def text_chat(
        self,
        message: str,
        history: list[dict[str, Any]] | None = None,
        language: str = "auto",
        diagnosis: dict[str, Any] | None = None,
        speak: bool = True,
    ) -> dict[str, Any]:
        message = (message or "").strip()
        lang = language if language in ("km", "en") else detect_language(message)
        return self._answer(message, history, lang, diagnosis, speak)

    def voice_chat(
        self,
        audio: bytes,
        filename: str,
        history: list[dict[str, Any]] | None = None,
        language: str = "auto",
        diagnosis: dict[str, Any] | None = None,
        speak: bool = True,
    ) -> dict[str, Any]:
        forced = language if language in ("km", "en") else None
        try:
            asr = self.ai.transcribe(audio, filename, language=forced or "auto")
        except AiUnavailable:
            lang = forced or "km"
            entry, uncertain = self._diagnosis_entry(diagnosis)
            offline_text = KM_VOICE_OFFLINE if lang == "km" else EN_VOICE_OFFLINE
            reply = f"{offline_text} {self.kb.fallback_answer(entry, lang, uncertain)}"
            result = self._reply(reply, lang, "knowledge_base", False, entry, speak)
            return {**result, "transcript": "", "transcript_language": lang}

        transcript = normalize_khmer_spacing(asr["text"])
        lang = forced or asr["language"]
        if not transcript:
            reply = KM_EMPTY_TRANSCRIPT if lang == "km" else EN_EMPTY_TRANSCRIPT
            result = self._reply(reply, lang, "knowledge_base", True, None, speak)
            return {**result, "transcript": "", "transcript_language": asr["language"]}

        result = self._answer(transcript, history, lang, diagnosis, speak, from_voice=True)
        return {**result, "transcript": transcript, "transcript_language": asr["language"]}

    # ── Internals ────────────────────────────────────────────────────────────

    def _diagnosis_entry(self, diagnosis: dict[str, Any] | None) -> tuple[dict[str, Any] | None, bool]:
        if not diagnosis:
            return None, False
        uncertain = bool(diagnosis.get("is_uncertain"))
        label = diagnosis.get("raw_top_label") if uncertain else diagnosis.get("top_label")
        entry = self.kb.entry_for_label(label)
        return entry, uncertain and entry is not None

    def _select_entry(
        self, question: str, diagnosis: dict[str, Any] | None
    ) -> tuple[dict[str, Any] | None, bool]:
        """(entry, uncertain): keyword hit in the question, else the current diagnosis entry, else none.
        A healthy-leaf hit ("is my plant healthy?") never overrides a scanned diagnosis."""
        hit = self.kb.search(question)
        if hit is not None and hit["disease_id"] == HEALTHY_DISEASE_ID:
            scanned, uncertain = self._diagnosis_entry(diagnosis)
            if scanned is not None:
                return scanned, uncertain
        if hit is not None:
            return hit, False
        return self._diagnosis_entry(diagnosis)

    def _scan_line(self, diagnosis: dict[str, Any] | None, language: str) -> str:
        if not diagnosis:
            return ""
        uncertain = bool(diagnosis.get("is_uncertain"))
        label = str((diagnosis.get("raw_top_label") if uncertain else diagnosis.get("top_label")) or "")
        entry = self.kb.entry_for_label(label)
        pct = f"{float(diagnosis.get('top_confidence') or 0.0) * 100:.1f}%"
        if language == "km":
            name = (diagnosis.get("advisory_kh") or {}).get("name") or (entry or {}).get("disease_name_kh") or label
            return KM_SCAN_LINE.format(name=name, label=label, pct=pct) + (KM_SCAN_UNCERTAIN if uncertain else "")
        name = (entry or {}).get("disease_name_en") or label
        return EN_SCAN_LINE.format(name=name, label=label, pct=pct) + (EN_SCAN_UNCERTAIN if uncertain else "")

    def smalltalk_reply(self, kind: str, language: str, diagnosis: dict[str, Any] | None) -> str:
        if kind == "thanks":
            return KM_THANKS_REPLY if language == "km" else EN_THANKS_REPLY
        entry, uncertain = self._diagnosis_entry(diagnosis)
        return greeting_text(language, entry, uncertain)

    def build_messages(
        self,
        question: str,
        history: list[dict[str, Any]] | None,
        language: str,
        entry: dict[str, Any] | None,
        diagnosis: dict[str, Any] | None,
        from_voice: bool = False,
    ) -> list[dict[str, str]]:
        system = KM_SYSTEM_PROMPT if language == "km" else EN_SYSTEM_PROMPT
        if from_voice:
            system += "\n" + (KM_VOICE_NOTE if language == "km" else EN_VOICE_NOTE)
        header = KM_FACTS_HEADER if language == "km" else EN_FACTS_HEADER
        facts = self.kb.facts_text(entry, language)
        scan = self._scan_line(diagnosis, language)
        content = f"{system}\n\n{header}\n{facts}" + (f"\n{scan}" if scan else "")

        messages = [{"role": "system", "content": content}]
        turns = [
            {"role": turn["role"], "content": str(turn["content"]).strip()[:MAX_HISTORY_TURN_CHARS]}
            for turn in (history or [])
            if isinstance(turn, dict)
            and turn.get("role") in ("user", "assistant")
            and str(turn.get("content") or "").strip()
        ]
        messages.extend(turns[-MAX_HISTORY_TURNS:])
        messages.append({"role": "user", "content": question})
        return messages

    def _answer(
        self,
        question: str,
        history: list[dict[str, Any]] | None,
        language: str,
        diagnosis: dict[str, Any] | None,
        speak: bool,
        from_voice: bool = False,
    ) -> dict[str, Any]:
        kind = smalltalk_kind(question)
        if kind is not None:
            entry = self._diagnosis_entry(diagnosis)[0]
            return self._reply(self.smalltalk_reply(kind, language, diagnosis), language, "smalltalk",
                               self.ai.llm_available(), entry, speak, offline_notice=False)
        entry, uncertain = self._select_entry(question, diagnosis)
        try:
            reply = self.ai.generate(
                self.build_messages(question, history, language, entry, diagnosis, from_voice=from_voice),
                max_new_tokens=MAX_NEW_TOKENS,
            )
        except AiUnavailable:
            return self._reply(self.kb.fallback_answer(entry, language, uncertain), language,
                               "knowledge_base", False, entry, speak)
        if not _reply_matches_language(reply, language):
            logger.info("LLM reply rejected (empty or not in %s); using the knowledge base answer.", language)
            return self._reply(self.kb.fallback_answer(entry, language, uncertain), language,
                               "knowledge_base", True, entry, speak)
        return self._reply(reply, language, "llm", True, entry, speak)

    def _reply(
        self,
        reply: str,
        language: str,
        source: str,
        ai_online: bool,
        entry: dict[str, Any] | None,
        speak: bool,
        offline_notice: bool = True,
    ) -> dict[str, Any]:
        notice = None
        if not ai_online and offline_notice:
            notice = KM_NOTICE if language == "km" else EN_NOTICE
        name_key = "disease_name_kh" if language == "km" else "disease_name_en"
        return {
            "reply": reply,
            "language": language,
            "source": source,
            "ai_online": ai_online,
            "notice": notice,
            "disease_id": entry["disease_id"] if entry else None,
            "disease_name": entry[name_key] if entry else None,
            "grounded_sources": list(entry.get("sources", [])) if entry else [],
            "audio_url": self._speak(reply, language) if speak else "",
        }

    def _speak(self, text: str, language: str) -> str:
        """TTS never fails the chat: any error -> empty audio_url."""
        try:
            return self.tts.synthesize(text, language)["audio_url"]
        except TtsUnavailable:
            return ""
        except Exception as exc:  # noqa: BLE001 - a TTS bug must not break the text answer
            logger.warning("TTS error ignored (%s).", type(exc).__name__)
            return ""


# ── Prewarm CLI ──────────────────────────────────────────────────────────────

def prewarm_texts(kb: KnowledgeService) -> list[tuple[str, str]]:
    """Every deterministic (text, language) the chat can speak without the AI server."""
    texts: list[tuple[str, str]] = []
    for lang in ("km", "en"):
        voice_offline = KM_VOICE_OFFLINE if lang == "km" else EN_VOICE_OFFLINE
        for entry in [*kb.entries, None]:
            for uncertain in ((False, True) if entry is not None else (False,)):
                answer = kb.fallback_answer(entry, lang, uncertain)
                texts.append((answer, lang))
                texts.append((f"{voice_offline} {answer}", lang))
        texts.append((KM_EMPTY_TRANSCRIPT if lang == "km" else EN_EMPTY_TRANSCRIPT, lang))
        texts.append((KM_THANKS_REPLY if lang == "km" else EN_THANKS_REPLY, lang))
        texts.append((greeting_text(lang, None, False), lang))
        if kb.entries:
            texts.append((greeting_text(lang, kb.entries[0], True), lang))
        for entry in kb.entries:
            texts.append((greeting_text(lang, entry, False), lang))
    return list(dict.fromkeys(texts))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="FieldEcho chat utilities")
    parser.add_argument("--prewarm-audio", action="store_true",
                        help="Generate TTS clips for every knowledge-base fallback answer (needs internet once).")
    args = parser.parse_args(argv)
    if not args.prewarm_audio:
        parser.print_help()
        return 0

    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    kb = KnowledgeService()
    tts = TtsService()
    generated = cached = failed = 0
    texts = prewarm_texts(kb)
    for i, (text, lang) in enumerate(texts, 1):
        try:
            result = tts.synthesize(text, lang)
        except TtsUnavailable:
            failed += 1
            print(f"[{i}/{len(texts)}] failed ({lang})")
            continue
        if result["cached"]:
            cached += 1
        else:
            generated += 1
            print(f"[{i}/{len(texts)}] generated {result['path'].name} ({lang})")
    print(f"Prewarm done: {generated} generated, {cached} already cached, {failed} failed (total {len(texts)}).")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
