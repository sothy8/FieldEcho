"""Telegram BotFather alert service with offline queue support."""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import requests

BACKEND_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BACKEND_DIR / "telegram_config.json"
QUEUE_DIR = BACKEND_DIR / "queued_alerts"


class TelegramAlertService:
    """Sends rice leaf disease alerts (photo + caption) to a Telegram bot."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        QUEUE_DIR.mkdir(parents=True, exist_ok=True)
        self.config: dict[str, Any] = {
            "bot_token": os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
            "chat_id": os.getenv("TELEGRAM_CHAT_ID", "").strip(),
            "auto_alert": os.getenv("TELEGRAM_AUTO_ALERT", "false").strip().lower() in ("1", "true", "yes"),
            "min_confidence": float(os.getenv("TELEGRAM_MIN_CONFIDENCE", "0.60")),
        }
        self._load_config()

    def _load_config(self) -> None:
        if CONFIG_PATH.exists():
            try:
                saved = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
                for key, val in saved.items():
                    if key in ("bot_token", "chat_id") and not str(val or "").strip():
                        continue
                    self.config[key] = val
            except Exception:
                pass

    def save_config(self, updates: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            for key in ("bot_token", "chat_id", "auto_alert", "min_confidence"):
                if key in updates:
                    self.config[key] = updates[key]
            CONFIG_PATH.write_text(json.dumps(self.config, indent=2), encoding="utf-8")
        return self.get_public_config()

    def get_public_config(self) -> dict[str, Any]:
        token = self.config.get("bot_token", "")
        masked = f"{token[:6]}...{token[-4:]}" if len(token) > 12 else ("*" * len(token) if token else "")
        return {
            "configured": bool(token and self.config.get("chat_id")),
            "bot_token_masked": masked,
            "has_token": bool(token),
            "chat_id": self.config.get("chat_id", ""),
            "auto_alert": bool(self.config.get("auto_alert", False)),
            "min_confidence": float(self.config.get("min_confidence", 0.60)),
            "queued_count": len(list(QUEUE_DIR.glob("*.json"))),
        }

    def test_connection(self) -> dict[str, Any]:
        token = self.config.get("bot_token", "").strip()
        chat_id = str(self.config.get("chat_id", "")).strip()
        if not token or not chat_id:
            return {"ok": False, "error": "Please enter both Bot Token and Chat ID first."}

        try:
            me = requests.get(f"https://api.telegram.org/bot{token}/getMe", timeout=6).json()
            if not me.get("ok"):
                return {"ok": False, "error": f"Invalid Bot Token: {me.get('description', 'Unknown error')}"}

            bot_username = me["result"].get("username", "FieldEchoBot")
            msg_resp = requests.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={
                    "chat_id": chat_id,
                    "text": (
                        "<b>FieldEcho Connected</b>\n"
                        f"Bot: @{bot_username}\n"
                        f"Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
                        "Ready to receive rice leaf disease alerts."
                    ),
                    "parse_mode": "HTML",
                },
                timeout=6,
            ).json()

            if not msg_resp.get("ok"):
                return {
                    "ok": False,
                    "error": f"Bot valid (@{bot_username}), but failed to message Chat ID: {msg_resp.get('description')}",
                }
            return {"ok": True, "bot_username": bot_username}
        except requests.RequestException as exc:
            return {
                "ok": False,
                "error": f"Network unreachable (if you are on drone Wi-Fi, switch to internet to test): {exc}",
            }

    @staticmethod
    def _build_caption(
        label: str,
        confidence: float,
        is_uncertain: bool,
        advisory: dict[str, str],
        note: str = "",
    ) -> str:
        pct = f"{confidence * 100:.1f}%"
        status_icon = "⚠️" if not is_uncertain else "🔍"
        lines = [
            f"{status_icon} <b>FieldEcho Rice Leaf Alert</b>",
            f"<b>Diagnosis:</b> {label} ({pct})",
            f"<b>Severity:</b> {advisory.get('severity', 'Unknown')}",
            f"<b>Summary:</b> {advisory.get('summary', '')}",
            f"<b>Action:</b> {advisory.get('action', '')}",
            f"<b>Time:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        ]
        if note:
            lines.append(f"<b>Field Note:</b> {note}")
        return "\n".join(lines)

    def send_alert(
        self,
        image_bytes: bytes,
        label: str,
        confidence: float,
        is_uncertain: bool,
        advisory: dict[str, str],
        note: str = "",
    ) -> dict[str, Any]:
        token = self.config.get("bot_token", "").strip()
        chat_id = str(self.config.get("chat_id", "")).strip()
        if not token or not chat_id:
            return {"ok": False, "status": "unconfigured", "error": "Telegram Bot Token or Chat ID is not configured."}

        caption = self._build_caption(label, confidence, is_uncertain, advisory, note)
        try:
            resp = requests.post(
                f"https://api.telegram.org/bot{token}/sendPhoto",
                data={"chat_id": chat_id, "caption": caption, "parse_mode": "HTML"},
                files={"photo": ("rice_leaf_crop.jpg", image_bytes, "image/jpeg")},
                timeout=8,
            ).json()

            if resp.get("ok"):
                return {"ok": True, "status": "sent"}
            return {"ok": False, "status": "api_error", "error": resp.get("description", "Telegram API error")}
        except requests.RequestException as exc:
            # Offline queue so alerts are never lost when connected to drone Wi-Fi
            ts = int(time.time() * 1000)
            img_path = QUEUE_DIR / f"alert_{ts}.jpg"
            meta_path = QUEUE_DIR / f"alert_{ts}.json"
            img_path.write_bytes(image_bytes)
            meta_path.write_text(
                json.dumps({"caption": caption, "image_file": img_path.name, "created_at": ts}),
                encoding="utf-8",
            )
            return {
                "ok": False,
                "status": "queued",
                "queued_count": len(list(QUEUE_DIR.glob("*.json"))),
                "error": f"No internet (likely on drone Wi-Fi). Alert queued locally: {exc}",
            }

    def flush_queue(self) -> dict[str, Any]:
        token = self.config.get("bot_token", "").strip()
        chat_id = str(self.config.get("chat_id", "")).strip()
        if not token or not chat_id:
            return {"ok": False, "sent": 0, "remaining": len(list(QUEUE_DIR.glob("*.json"))), "error": "Not configured."}

        sent = 0
        failed = 0
        for meta_path in sorted(QUEUE_DIR.glob("*.json")):
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                img_path = QUEUE_DIR / meta["image_file"]
                if not img_path.exists():
                    meta_path.unlink(missing_ok=True)
                    continue
                resp = requests.post(
                    f"https://api.telegram.org/bot{token}/sendPhoto",
                    data={"chat_id": chat_id, "caption": meta["caption"], "parse_mode": "HTML"},
                    files={"photo": ("rice_leaf_crop.jpg", img_path.read_bytes(), "image/jpeg")},
                    timeout=8,
                ).json()
                if resp.get("ok"):
                    sent += 1
                    img_path.unlink(missing_ok=True)
                    meta_path.unlink(missing_ok=True)
                else:
                    failed += 1
            except requests.RequestException:
                failed += 1
                break

        return {"ok": failed == 0, "sent": sent, "remaining": len(list(QUEUE_DIR.glob("*.json")))}
