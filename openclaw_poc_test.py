"""POC test: send a structured JSON command to OpenClaw via REST.

Reads `.env` for OPENCLAW_GATEWAY_URL, OPENCLAW_TOKEN, and OPENCLAW_SESSION_ID.
If OPENCLAW_SESSION_ID is not present, attempts to create a session.
"""
import os
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[0]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from openclaw_rest_client import OpenClawClient


def load_dotenv(path=".env"):
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


def main():
    load_dotenv()
    gateway = os.getenv("OPENCLAW_GATEWAY_URL") or os.getenv("TELEGRAM_GATEWAY_URL") or "http://127.0.0.1:18789"
    token = os.getenv("OPENCLAW_TOKEN") or os.getenv("TELEGRAM_TOKEN") or None
    session_id = os.getenv("OPENCLAW_SESSION_ID")

    client = OpenClawClient(gateway_url=gateway, token=token)

    if not session_id:
        print("No OPENCLAW_SESSION_ID provided — attempting to create a session...")
        sid = client.create_session(name="poc_session")
        if sid:
            print("Created session:", sid)
            session_id = sid
        else:
            print("Could not create session; set OPENCLAW_SESSION_ID in .env and retry.")
            # continue anyway if user provided

    # load example payload
    cfg_path = Path(__file__).parent / "openclaw_session_config.json"
    if cfg_path.exists():
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        payload = cfg.get("initial_payload")
    else:
        payload = {"command": "analyze_file", "params": {"path": "C:/projects/data.csv"}, "context": "Потрібно знайти аномалії"}

    if not session_id:
        print("No session id; aborting send.")
        return

    print("Sending payload to session", session_id)
    res = client.send_message(session_id, payload)
    print("Response status:", res.get("status"))
    print("Response body:")
    try:
        print(json.dumps(res.get("body"), ensure_ascii=False, indent=2))
    except Exception:
        print(res.get("body"))


if __name__ == "__main__":
    main()
