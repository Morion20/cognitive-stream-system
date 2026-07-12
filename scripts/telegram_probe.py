"""Simple Telegram gateway probe for local integration testing.

Reads `.env` in the repo root for `TELEGRAM_GATEWAY_URL`, `TELEGRAM_TOKEN`,
and `TELEGRAM_CHAT_ID`, starts the gateway client, attempts a websocket send
and prints diagnostics, then exits.
"""
import os
import time
import json
import sys


def load_dotenv(path=".env"):
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())


def main():
    load_dotenv()
    gateway_url = os.getenv("TELEGRAM_GATEWAY_URL", "ws://127.0.0.1:18789")
    token = os.getenv("TELEGRAM_TOKEN", "")
    chat = os.getenv("TELEGRAM_CHAT_ID")
    try:
        chat_id = int(chat) if chat else None
    except Exception:
        chat_id = None

    print("Probe settings:", gateway_url, token[:8] + "..." if token else "(no token)", chat_id)

    try:
        # Ensure workspace root is on sys.path so `backend` package is importable
        from pathlib import Path
        repo_root = Path(__file__).resolve().parents[1]
        if str(repo_root) not in sys.path:
            sys.path.insert(0, str(repo_root))

        from backend.telegram_environment import TelegramGateway
    except Exception as exc:
        print("Failed to import TelegramGateway:", exc)
        sys.exit(2)

    gw = TelegramGateway(gateway_url=gateway_url, token=token, chat_id=chat_id or 0)
    print("Starting background loop and connecting...")
    gw.start()

    # allow time to connect/auth
    time.sleep(3.0)

    print("WS connected:", bool(getattr(gw, "ws", None)))

    try:
        ok = gw.send_message("Probe: hello from integration test", via_cli=False, chat_id=chat_id)
        print("Send attempted, result:", ok)
    except Exception as exc:
        print("Send failed:", exc)

    print("Shutting down gateway client...")
    gw.stop()
    time.sleep(0.5)


if __name__ == "__main__":
    main()
