"""
OpenClaw file-based agent (to run under OpenClaw or standalone)

This script polls `openclaw_bridge/commands` and processes commands.
Processing in this PoC is minimal: it echoes payload and writes a response file.

Usage:
    python openclaw_file_agent.py --once
    python openclaw_file_agent.py           # runs forever with 2s sleep
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from openclaw_file_bridge import FileBridge


def process_command(cmd_meta: dict) -> dict:
    # Placeholder processing logic; replace with real agent logic
    payload = cmd_meta.get("payload") or {}
    result = {"status": "ok", "processed_ts": int(time.time()), "echo": payload}
    return {"id": cmd_meta.get("id"), "result": result}


def run_once(base_path: str):
    bridge = FileBridge(base_path)
    pending = bridge.read_pending_commands()
    if not pending:
        print("No pending commands")
        return
    for fpath, meta in pending:
        try:
            print("Processing", fpath.name)
            resp = process_command(meta.get("payload") if isinstance(meta, dict) else meta)
            bridge.write_response(meta.get("id") if isinstance(meta, dict) else fpath.stem, resp)
            # after processing remove command file
            try:
                fpath.unlink()
            except Exception:
                pass
        except Exception as e:
            print("Failed processing", fpath.name, e)


def run_loop(base_path: str, interval: float = 2.0):
    bridge = FileBridge(base_path)
    print("OpenClaw file agent started, polling", base_path)
    try:
        while True:
            pending = bridge.read_pending_commands()
            for fpath, meta in pending:
                try:
                    print("Processing", fpath.name)
                    resp = process_command(meta.get("payload") if isinstance(meta, dict) else meta)
                    bridge.write_response(meta.get("id") if isinstance(meta, dict) else fpath.stem, resp)
                    try:
                        fpath.unlink()
                    except Exception:
                        pass
                except Exception as e:
                    print("Failed processing", fpath.name, e)
            time.sleep(interval)
    except KeyboardInterrupt:
        print("Stopping agent")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="Process pending commands once and exit")
    parser.add_argument("--base", default="openclaw_bridge", help="Base path for bridge folders")
    args = parser.parse_args()
    if args.once:
        run_once(args.base)
    else:
        run_loop(args.base)
