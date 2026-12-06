"""Start the FieldEcho FastAPI server using settings from .env."""

from __future__ import annotations

import os
import socket
from pathlib import Path
from urllib.parse import urlparse

import uvicorn
from dotenv import load_dotenv

from backend.app import trigger_shutdown

ROOT_DIR = Path(__file__).resolve().parent


def get_local_ip() -> str:
    """Return the primary LAN IP address, or 127.0.0.1 if unavailable."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def main() -> None:
    load_dotenv(ROOT_DIR / ".env")

    host = os.getenv("SERVER_HOST", "0.0.0.0").strip() or "0.0.0.0"
    port = int(os.getenv("SERVER_PORT", "8000"))
    local_ip = get_local_ip()
    ai_host = urlparse(os.getenv("AI_SERVER_URL", "").strip()).hostname
    chat_on = os.getenv("TELEGRAM_CHAT_ENABLED", "true").strip().lower() in ("1", "true", "yes")

    print("==================================================")
    print("  FieldEcho Server Starting")
    print("==================================================")
    print(f"  Laptop URL : http://127.0.0.1:{port}")
    print(f"  Phone URL  : http://{local_ip}:{port}")
    print(f"  AI server  : {ai_host or 'not configured'}")
    print(f"  Telegram chat: {'on' if chat_on else 'off'}")
    print("==================================================")
    print()

    config = uvicorn.Config(
        "backend.app:app",
        host=host,
        port=port,
        timeout_graceful_shutdown=2,
    )
    server = uvicorn.Server(config)
    orig_handle_exit = server.handle_exit

    def _handle_exit(sig: int, frame: object) -> None:
        trigger_shutdown()
        orig_handle_exit(sig, frame)

    server.handle_exit = _handle_exit  # type: ignore[method-assign]

    try:
        server.run()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
