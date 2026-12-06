"""Shared pytest setup: test env vars are set BEFORE any backend import (dotenv never overrides them)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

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
