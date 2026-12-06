"""Rice disease knowledge base (KB) lookup, keyword retrieval and Khmer-first fallback answers."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent
KB_PATH = BACKEND_DIR / "data" / "disease_knowledge_base.json"

# Model output label (9-class rice_v1 + legacy 4-class) -> KB disease_id
LABEL_TO_DISEASE_ID: dict[str, str] = {
    "bacterial_leaf_blight": "bacterial_leaf_blight",
    "Bacterialblight": "bacterial_leaf_blight",
    "bacterial_leaf_streak": "bacterial_leaf_streak",
    "bacterial_panicle_blight": "bacterial_panicle_blight",
    "blast": "rice_blast",
    "Blast": "rice_blast",
    "brown_spot": "brown_spot",
    "Brownspot": "brown_spot",
    "downy_mildew": "downy_mildew",
    "hispa": "rice_hispa",
    "normal": "healthy_leaf",
    "tungro": "tungro",
    "Tungro": "tungro",
}

_KHMER_RE = re.compile(r"[\u1780-\u17FF\u19E0-\u19FF]")
_ASCII_LETTER_RE = re.compile(r"[A-Za-z]")

KM_UNCERTAIN_PREFIX = "ការស្កេនចុងក្រោយមិនទាន់ច្បាស់ទេ។ "
EN_UNCERTAIN_PREFIX = "The last scan is not certain. "
KM_NO_ENTRY = "សូមស្កេនស្លឹកស្រូវជាមុនសិន ឬសួរអំពីជំងឺជាក់លាក់មួយ។ មូលដ្ឋានចំណេះដឹងមានព័ត៌មានអំពី៖ {names}។"
EN_NO_ENTRY = "Please scan a rice leaf first or ask about a specific disease. The knowledge base covers: {names}."


# Spaces between two Khmer characters (the first not a sentence/section mark): Khmer writes words together,
# but the ASR model puts a space between every word.
_KHMER_INNER_SPACE_RE = re.compile(
    r"(?<=[\u1780-\u17D3\u17D8-\u17FF\u19E0-\u19FF])[ \u00a0\u200b]+(?=[\u1780-\u17FF\u19E0-\u19FF])"
)


def normalize_khmer_spacing(text: str) -> str:
    """Remove spaces between Khmer words (kept after ។ ៕ ៖ ៗ and next to non-Khmer text)."""
    return _KHMER_INNER_SPACE_RE.sub("", text or "")


def contains_khmer(text: str) -> bool:
    return bool(_KHMER_RE.search(text or ""))


def detect_language(text: str) -> str:
    """Khmer if any Khmer character, else English if any ASCII letter, else Khmer (the default)."""
    if contains_khmer(text):
        return "km"
    if _ASCII_LETTER_RE.search(text or ""):
        return "en"
    return "km"


class KnowledgeService:
    """Loads the disease KB once and answers lookups for chat grounding and offline fallback."""

    def __init__(self, kb_path: Path | None = None) -> None:
        path = kb_path or KB_PATH
        self.entries: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))
        self._by_id = {entry["disease_id"]: entry for entry in self.entries}

    def get(self, disease_id: str | None) -> dict[str, Any] | None:
        if not disease_id:
            return None
        return self._by_id.get(disease_id)

    def entry_for_label(self, label: str | None) -> dict[str, Any] | None:
        """Map a model label (or a KB disease_id) to its KB entry; None for unknown/Uncertain."""
        if not label:
            return None
        return self.get(LABEL_TO_DISEASE_ID.get(label, label))

    def search(self, question: str) -> dict[str, Any] | None:
        """Entry whose keywords appear most often in the question (substring match), ties broken by the
        longest matched keyword; None if no hit."""
        q = (question or "").lower()
        if not q.strip():
            return None
        best: dict[str, Any] | None = None
        best_score = (0, 0)
        for entry in self.entries:
            matched = [kw for kw in entry.get("keywords", []) if kw and kw.lower() in q]
            score = (len(matched), max((len(kw) for kw in matched), default=0))
            if score > best_score:
                best, best_score = entry, score
        return best

    def all_names(self, language: str = "km") -> list[str]:
        key = "disease_name_kh" if language == "km" else "disease_name_en"
        return [entry[key] for entry in self.entries]

    def facts_text(self, entry: dict[str, Any] | None, language: str = "km") -> str:
        """Facts block for the LLM prompt, in the reply language."""
        if entry is None:
            if language == "km":
                return "ជំងឺដែលមានក្នុងមូលដ្ឋានចំណេះដឹង៖ " + ", ".join(self.all_names("km"))
            return "Diseases in the knowledge base: " + ", ".join(self.all_names("en"))

        if language == "km":
            steps = entry.get("treatment_steps_kh", [])
            lines = [
                f"ជំងឺ៖ {entry['disease_name_kh']} ({entry['disease_name_en']})",
                f"ប្រភេទមេរោគ៖ {entry.get('pathogen_type', '')}",
                f"រោគសញ្ញា៖ {entry.get('symptoms_kh', '')}",
                f"លក្ខខណ្ឌអំណោយផល៖ {entry.get('favorable_conditions_kh', '')}",
                f"កម្រិតហានិភ័យ៖ {entry.get('risk_level_kh', '')}",
                "វិធានការណែនាំ៖",
                *[f"{i}. {step}" for i, step in enumerate(steps, 1)],
                f"ការការពារ៖ {entry.get('prevention_kh', '')}",
            ]
        else:
            steps = entry.get("treatment_steps_en", [])
            lines = [
                f"Disease: {entry['disease_name_en']}",
                f"Pathogen: {entry.get('pathogen_type', '')}",
                f"Symptoms: {entry.get('symptoms', '')}",
                f"Favorable conditions: {entry.get('favorable_conditions', '')}",
                f"Risk level: {entry.get('risk_level', '')}",
                "Recommended actions:",
                *[f"{i}. {step}" for i, step in enumerate(steps, 1)],
                f"Prevention: {entry.get('prevention', '')}",
            ]
        return "\n".join(lines)

    def fallback_answer(self, entry: dict[str, Any] | None, language: str = "km", uncertain: bool = False) -> str:
        """Deterministic KB answer per (entry, language, uncertain); never includes a confidence number."""
        if entry is None:
            if language == "km":
                return KM_NO_ENTRY.format(names=", ".join(self.all_names("km")))
            return EN_NO_ENTRY.format(names=", ".join(self.all_names("en")))

        if language == "km":
            steps = " ".join(f"{i}. {s}" for i, s in enumerate(entry.get("treatment_steps_kh", [])[:3], 1))
            text = (
                f"{entry['disease_name_kh']}។ កម្រិតហានិភ័យ៖ {entry.get('risk_level_kh', '')}។ "
                f"វិធានការណែនាំ៖ {steps} "
                "សូមពិគ្រោះជាមួយមន្ត្រីកសិកម្មមូលដ្ឋាន ប្រសិនបើជំងឺរាលដាល។"
            )
            return (KM_UNCERTAIN_PREFIX + text) if uncertain else text

        steps = " ".join(f"{i}. {s}" for i, s in enumerate(entry.get("treatment_steps_en", [])[:3], 1))
        text = (
            f"{entry['disease_name_en']}. Risk level: {entry.get('risk_level', '')}. "
            f"Recommended actions: {steps} "
            "Please consult your local agriculture officer if the disease spreads."
        )
        return (EN_UNCERTAIN_PREFIX + text) if uncertain else text
