"""Send a simple test message via Telegram Bot HTTP API using `.env` values."""
import os
import sys
import time
from pathlib import Path
from urllib import request, parse


def load_dotenv(path=".env"):
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


def main():
    load_dotenv()
    token = os.getenv("TELEGRAM_TOKEN")
    chat = os.getenv("TELEGRAM_CHAT_ID")
    if not token or not chat:
        print("Missing TELEGRAM_TOKEN or TELEGRAM_CHAT_ID in environment/.env")
        sys.exit(2)

    text = f"Test message from repo probe at {time.strftime('%Y-%m-%d %H:%M:%S')}"
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = parse.urlencode({"chat_id": chat, "text": text}).encode()
    req = request.Request(url, data=data, headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with request.urlopen(req, timeout=10) as resp:
            body = resp.read().decode(errors="ignore")
            print("HTTP status:", resp.status)
            print("Response:", body[:1000])
    except Exception as exc:
        print("Send failed:", exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
