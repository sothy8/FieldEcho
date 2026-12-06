from __future__ import annotations

import re
from pathlib import Path

import pytest

from backend.knowledge_service import (
    LABEL_TO_DISEASE_ID,
    KnowledgeService,
    contains_khmer,
    detect_language,
    normalize_khmer_spacing,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
LABELS_PATH = ROOT_DIR / "models" / "rice_v1" / "labels.txt"
LEGACY_LABELS = ["Bacterialblight", "Blast", "Brownspot", "Tungro"]
KHMER_FIELDS = ["disease_name_kh", "symptoms_kh", "favorable_conditions_kh", "prevention_kh", "risk_level_kh"]


@pytest.fixture(scope="module")
def kb() -> KnowledgeService:
    return KnowledgeService()


def test_kb_has_12_entries_with_khmer_fields(kb):
    assert len(kb.entries) == 12
    for entry in kb.entries:
        for field in KHMER_FIELDS:
            assert entry.get(field), (entry["disease_id"], field)
            assert contains_khmer(entry[field]), (entry["disease_id"], field)
        assert entry["treatment_steps_kh"] and all(contains_khmer(s) for s in entry["treatment_steps_kh"])
        assert entry["keywords"] and any(contains_khmer(k) for k in entry["keywords"])
        assert isinstance(entry["kh_review_needed"], list) and entry["kh_review_needed"]


def test_every_model_label_maps_to_kb_entry(kb):
    # models/ is git-ignored, so also check the documented 9-class set in case the file is absent
    labels = (
        [line.strip() for line in LABELS_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
        if LABELS_PATH.exists()
        else []
    )
    expected = {
        "bacterial_leaf_blight", "bacterial_leaf_streak", "bacterial_panicle_blight", "blast",
        "brown_spot", "downy_mildew", "hispa", "normal", "tungro",
    }
    for label in set(labels) | expected | set(LEGACY_LABELS):
        assert label in LABEL_TO_DISEASE_ID, label
        assert kb.entry_for_label(label) is not None, label


def test_entry_for_label_uncertain_is_none(kb):
    assert kb.entry_for_label("Uncertain") is None
    assert kb.entry_for_label(None) is None


@pytest.mark.parametrize(
    "question, disease_id",
    [
        ("ជំងឺប្លាសព្យាបាលយ៉ាងដូចម្ដេច?", "rice_blast"),
        ("តើជំងឺទុងហ្គ្រោរាលដាលដោយរបៀបណា?", "tungro"),
        ("ស្លឹកមានចំណុចត្នោតចង្អៀត", "narrow_brown_leaf_spot"),
        ("How do I treat brown spot?", "brown_spot"),
        ("What causes bacterial leaf streak?", "bacterial_leaf_streak"),
        ("Is downy mildew dangerous?", "downy_mildew"),
    ],
)
def test_search_by_keywords(kb, question, disease_id):
    entry = kb.search(question)
    assert entry is not None and entry["disease_id"] == disease_id


def test_search_no_hit(kb):
    assert kb.search("hello there") is None
    assert kb.search("") is None


@pytest.mark.parametrize(
    "question",
    [
        "តើវីរុសអ្វីខ្លះធ្វើឱ្យស្រូវឈឺ?",
        "ស្លឹកចង្អៀត",
        "ស្លឹករលាកដោយថ្ងៃ",
        "តើដំបៅស្លឹកនេះធ្ងន់ធ្ងរទេ?",
        "ខ្នងស្លឹកមានចំណុចពណ៌ត្នោត",
    ],
)
def test_generic_khmer_words_are_not_keywords(kb, question):
    assert kb.search(question) is None


@pytest.mark.parametrize(
    "text, lang",
    [
        ("តើស្រូវខ្ញុំមានជំងឺអ្វី?", "km"),
        ("What disease does my rice have?", "en"),
        ("blast ព្យាបាលយ៉ាងម៉េច", "km"),
        ("12345 ?", "km"),
        ("", "km"),
    ],
)
def test_detect_language(text, lang):
    assert detect_language(text) == lang


def test_fallback_answer_km(kb):
    entry = kb.get("rice_blast")
    text = kb.fallback_answer(entry, "km")
    assert contains_khmer(text)
    assert entry["disease_name_kh"] in text
    assert "%" not in text
    assert not re.search(r"\d+\.\d+", text)  # no confidence-like numbers
    assert text == kb.fallback_answer(entry, "km")  # deterministic
    uncertain = kb.fallback_answer(entry, "km", uncertain=True)
    assert uncertain != text and uncertain.endswith(text)


def test_fallback_answer_en_and_no_entry(kb):
    en = kb.fallback_answer(kb.get("tungro"), "en")
    assert en.startswith("Rice Tungro Disease.") and not contains_khmer(en)
    assert contains_khmer(kb.fallback_answer(None, "km"))
    assert "scan a rice leaf" in kb.fallback_answer(None, "en")


def test_facts_text_language(kb):
    entry = kb.get("brown_spot")
    assert entry["symptoms_kh"] in kb.facts_text(entry, "km")
    en = kb.facts_text(entry, "en")
    assert entry["symptoms"] in en and entry["symptoms_kh"] not in en
    assert len(kb.all_names("km")) == 12


@pytest.mark.parametrize(
    "text, expected",
    [
        ("តើ ខ្ញុំ ត្រូវ ធ្វើ", "តើខ្ញុំត្រូវធ្វើ"),
        ("blast ព្យាបាល", "blast ព្យាបាល"),
        ("ល្អ។ ដើម្បី", "ល្អ។ ដើម្បី"),
        ("ខាងក្រោម៖ ១", "ខាងក្រោម៖ ១"),
        ("ក\u200bខ\u00a0គ", "កខគ"),
        ("What is blast?", "What is blast?"),
        ("", ""),
    ],
)
def test_normalize_khmer_spacing(text, expected):
    assert normalize_khmer_spacing(text) == expected
