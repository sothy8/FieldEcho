from __future__ import annotations

from datetime import datetime

import pytest

import backend.telegram_service as tg
from backend.model_service import DISEASE_ADVISORIES, DISEASE_ADVISORIES_KH, UNCERTAIN_ADVISORY_KH

FIXED_NOW = datetime(2025, 1, 2, 3, 4, 5)
UNCERTAIN_EN = {
    "severity": "Uncertain",
    "summary": "Low confidence — may be a healthy leaf, background, or unclear angle.",
    "action": "Zoom/crop closer onto a single leaf or recapture in better lighting.",
}


class _FixedDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return FIXED_NOW


@pytest.fixture(autouse=True)
def _freeze_time(monkeypatch):
    monkeypatch.setattr(tg, "datetime", _FixedDatetime)


def _legacy_english_caption(label, confidence, is_uncertain, advisory, note=""):
    """The caption format before Khmer support, reproduced literally."""
    pct = f"{confidence * 100:.1f}%"
    icon = "⚠️" if not is_uncertain else "🔍"
    lines = [
        f"{icon} <b>FieldEcho Rice Leaf Alert</b>",
        f"<b>Diagnosis:</b> {label} ({pct})",
        f"<b>Severity:</b> {advisory.get('severity', 'Unknown')}",
        f"<b>Summary:</b> {advisory.get('summary', '')}",
        f"<b>Action:</b> {advisory.get('action', '')}",
        "<b>Time:</b> 2025-01-02 03:04:05",
    ]
    if note:
        lines.append(f"<b>Field Note:</b> {note}")
    return "\n".join(lines)


@pytest.mark.parametrize("label", ["blast", "tungro", "normal"])
def test_khmer_caption_uses_khmer_advisory(label):
    adv_kh = DISEASE_ADVISORIES_KH[label]
    caption = tg.TelegramAlertService._build_caption(
        label, 0.91, False, DISEASE_ADVISORIES[label], "", advisory_kh=adv_kh, language="km"
    )
    assert tg.KH_CAPTION_TITLE in caption
    assert adv_kh["name"] in caption
    assert adv_kh["severity"] in caption
    assert adv_kh["action"] in caption
    assert f"({label}) 91.0%" in caption
    assert "FieldEcho Rice Leaf Alert" not in caption


def test_khmer_caption_uncertain():
    caption = tg.TelegramAlertService._build_caption(
        "Uncertain", 0.42, True, UNCERTAIN_EN, "", advisory_kh=UNCERTAIN_ADVISORY_KH, language="km"
    )
    assert caption.startswith("🔍")
    assert UNCERTAIN_ADVISORY_KH["severity"] in caption
    assert UNCERTAIN_ADVISORY_KH["action"] in caption


@pytest.mark.parametrize(
    "label, confidence, is_uncertain, advisory, note",
    [
        ("blast", 0.873, False, DISEASE_ADVISORIES["blast"], ""),
        ("tungro", 0.6, False, DISEASE_ADVISORIES["tungro"], "North plot"),
        ("Uncertain", 0.42, True, UNCERTAIN_EN, ""),
    ],
)
def test_english_caption_unchanged(label, confidence, is_uncertain, advisory, note):
    expected = _legacy_english_caption(label, confidence, is_uncertain, advisory, note)
    # language="en" ignores the Khmer advisory
    assert (
        tg.TelegramAlertService._build_caption(
            label, confidence, is_uncertain, advisory, note,
            advisory_kh=DISEASE_ADVISORIES_KH.get(label, UNCERTAIN_ADVISORY_KH), language="en",
        )
        == expected
    )
    # Old positional call (no advisory_kh) keeps the English caption
    assert tg.TelegramAlertService._build_caption(label, confidence, is_uncertain, advisory, note) == expected


def test_chat_invite_only_when_enabled():
    adv_kh = DISEASE_ADVISORIES_KH["blast"]
    args = ("blast", 0.9, False, DISEASE_ADVISORIES["blast"], "")
    off = tg.TelegramAlertService._build_caption(*args, advisory_kh=adv_kh, language="km", chat_enabled=False)
    on = tg.TelegramAlertService._build_caption(*args, advisory_kh=adv_kh, language="km", chat_enabled=True)
    assert tg.KH_CAPTION_CHAT_INVITE not in off
    assert on.endswith(tg.KH_CAPTION_CHAT_INVITE)
    en = tg.TelegramAlertService._build_caption(*args, advisory_kh=adv_kh, language="en", chat_enabled=True)
    assert tg.KH_CAPTION_CHAT_INVITE not in en


class _FakeResp:
    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


def test_send_alert_posts_khmer_caption(tg_service, monkeypatch):
    calls = []

    def fake_post(url, data=None, files=None, timeout=None, **kwargs):
        calls.append({"url": url, "data": data, "files": files})
        return _FakeResp({"ok": True})

    monkeypatch.setattr(tg.requests, "post", fake_post)
    tg_service.config.update({"bot_token": "123456:TEST-TOKEN", "chat_id": "42"})
    assert tg_service.alert_language == "km"
    assert tg_service.chat_enabled is False  # conftest sets TELEGRAM_CHAT_ENABLED=false

    result = tg_service.send_alert(
        image_bytes=b"\xff\xd8fake",
        label="blast",
        confidence=0.88,
        is_uncertain=False,
        advisory=DISEASE_ADVISORIES["blast"],
        advisory_kh=DISEASE_ADVISORIES_KH["blast"],
    )
    assert result == {"ok": True, "status": "sent"}
    assert len(calls) == 1 and calls[0]["url"].endswith("/sendPhoto")
    caption = calls[0]["data"]["caption"]
    assert DISEASE_ADVISORIES_KH["blast"]["name"] in caption
    assert calls[0]["data"]["parse_mode"] == "HTML"


def test_send_alert_english_language_env(monkeypatch, tmp_path):
    monkeypatch.setenv("TELEGRAM_ALERT_LANGUAGE", "en")
    monkeypatch.setattr(tg, "CONFIG_PATH", tmp_path / "telegram_config.json")
    monkeypatch.setattr(tg, "QUEUE_DIR", tmp_path / "queued_alerts")
    service = tg.TelegramAlertService()
    service.config.update({"bot_token": "123456:TEST-TOKEN", "chat_id": "42"})
    captured = {}
    monkeypatch.setattr(
        tg.requests, "post",
        lambda url, data=None, files=None, timeout=None, **kw: captured.update(data) or _FakeResp({"ok": True}),
    )
    service.send_alert(b"x", "blast", 0.873, False, DISEASE_ADVISORIES["blast"], advisory_kh=DISEASE_ADVISORIES_KH["blast"])
    assert captured["caption"] == _legacy_english_caption("blast", 0.873, False, DISEASE_ADVISORIES["blast"])
