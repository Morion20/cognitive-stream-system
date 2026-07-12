#!/usr/bin/env python3
"""
bridge_worker.py — OpenCode delegation bridge for FileBridge.

Continuously polls openclaw_bridge/commands/ for incoming tasks,
delegates them to OpenCode via `opencode run --model ... "<message>"`,
and writes responses back to openclaw_bridge/responses/.

Uses OpenCode (free models, no API key needed in WSL).
Replaces the old OpenClaw bridge.

Usage:
    python bridge_worker.py                # run forever
    python bridge_worker.py --once         # process one batch and exit
    python bridge_worker.py --interval 3   # poll every 3 seconds
"""

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

# ── Configuration ──
OPENCODE_BIN = "~/.local/node_modules/.bin/opencode"
OPENCODE_MODEL = "deepseek/deepseek-v4-flash"  # user's DeepSeek API key (Anthropic-compatible)
OPENCODE_TIMEOUT = 900  # seconds (15 min) — complex coding tasks can take minutes
# opencode is inside WSL — bridge_worker runs on Windows, so we invoke via wsl.exe
import os
WSL_OPTS = ["-d", os.environ.get("WSL_DISTRO", "Ubuntu"), "-u", os.environ.get("WSL_USER", "morion")]


class BridgeWorker:
    def __init__(self, base_dir: str = "openclaw_bridge", interval: float = 3.0):
        self.base = Path(base_dir)
        self.commands = self.base / "commands"
        self.responses = self.base / "responses"
        self.commands.mkdir(parents=True, exist_ok=True)
        self.responses.mkdir(parents=True, exist_ok=True)
        self.interval = interval

    def run_forever(self):
        print(f"[bridge_worker] Started, base={self.base}, interval={self.interval}s")
        print(f"[bridge_worker] Model: {OPENCODE_MODEL}")
        print(f"[bridge_worker] Press Ctrl+C to stop")
        while True:
            try:
                self._process_batch()
            except Exception as exc:
                print(f"[bridge_worker] Error: {exc}", file=sys.stderr)
            time.sleep(self.interval)

    def run_once(self):
        self._process_batch()

    def _process_batch(self):
        """Process all pending command files."""
        pending = sorted(self.commands.glob("*.json"))
        if not pending:
            return
        for fpath in pending:
            try:
                self._process_one(fpath)
            except Exception as exc:
                print(f"[bridge_worker] Failed to process {fpath.name}: {exc}", file=sys.stderr)

    def _process_one(self, fpath: Path):
        """Process a single command file: delegate to OpenCode, write response."""
        with fpath.open("r", encoding="utf-8") as f:
            cmd_meta = json.load(f)

        cmd_id = cmd_meta.get("id", fpath.stem)
        payload = cmd_meta.get("payload", cmd_meta)
        task = payload.get("command", payload.get("text", ""))
        reason = payload.get("reason", "")

        if not task.strip():
            self._write_response(cmd_id, {
                "status": "skipped",
                "result": "empty command — nothing to delegate.",
            })
            try:
                fpath.unlink()
            except Exception:
                pass
            return

        # Build the message: combine task + reason for context
        message = task.strip()
        if reason.strip():
            message = f"{message}\n\nContext: {reason.strip()}"

        print(f"[bridge_worker] Delegating to OpenCode ({OPENCODE_MODEL}): {message[:120].encode('ascii','replace').decode()}...")
        sys.stdout.flush()

        # Call OpenCode via WSL with the prompt
        t0 = time.time()
        try:
            safe_message = message.replace('"', '\\"')
            proc = subprocess.run(
                ["wsl.exe"] + WSL_OPTS + [
                    "bash", "-c",
                    f'cd /home/morion && {OPENCODE_BIN} run --model {OPENCODE_MODEL} "{safe_message}"'
                ],
                capture_output=True,
                text=True,
                encoding='utf-8',
                errors='replace',
                timeout=OPENCODE_TIMEOUT + 30,
            )
        except subprocess.TimeoutExpired:
            print(f"[bridge_worker] TIMEOUT after {time.time()-t0:.0f}s", flush=True)
            self._write_response(cmd_id, {
                "status": "timeout",
                "result": f"OpenCode did not respond within {OPENCODE_TIMEOUT}s.",
            })
            try:
                fpath.unlink()
            except Exception:
                pass
            return
        except FileNotFoundError:
            print(f"[bridge_worker] WSL/opencode NOT FOUND", flush=True)
            self._write_response(cmd_id, {
                "status": "unavailable",
                "result": "WSL or opencode not found.",
            })
            try:
                fpath.unlink()
            except Exception:
                pass
            return

        elapsed = time.time() - t0
        stdout = proc.stdout
        stderr = proc.stderr

        if proc.returncode != 0:
            print(f"[bridge_worker] FAILED (exit={proc.returncode}, {elapsed:.0f}s): stderr={stderr[:200].encode('ascii','replace').decode()}", flush=True)
            self._write_response(cmd_id, {
                "status": "failed",
                "result": stderr or stdout or f"exit code {proc.returncode}",
                "exit_code": proc.returncode,
            })
        else:
            clean = re.sub(r'^>.*?\n', '', stdout)
            clean = clean.strip()

            if not clean:
                print(f"[bridge_worker] EMPTY stdout ({elapsed:.0f}s). stderr preview: {stderr[:200]}", flush=True)

            result_data = {
                "payloads": [
                    {"text": clean or stdout.strip()}
                ]
            }

            self._write_response(cmd_id, {
                "status": "done",
                "result": result_data,
                "raw": stdout,
            })
            print(f"[bridge_worker] DONE ({elapsed:.0f}s): {clean[:100].encode('ascii','replace').decode() if clean else '(empty)'}", flush=True)

        # Clean up command file after processing
        try:
            fpath.unlink()
        except Exception:
            pass

    def _write_response(self, cmd_id: str, response: dict):
        """Write response JSON to the responses directory."""
        resp_path = self.responses / f"{cmd_id}.response.json"
        try:
            with resp_path.open("w", encoding="utf-8") as f:
                json.dump(response, f, ensure_ascii=False, indent=2)
        except Exception as exc:
            print(f"[bridge_worker] Failed to write response: {exc}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description="OpenCode Bridge Worker")
    parser.add_argument("--once", action="store_true", help="Process one batch and exit")
    parser.add_argument("--interval", type=float, default=3.0, help="Poll interval in seconds")
    parser.add_argument("--base", type=str, default="openclaw_bridge", help="Base directory for commands/responses")
    args = parser.parse_args()

    worker = BridgeWorker(base_dir=args.base, interval=args.interval)
    if args.once:
        worker.run_once()
    else:
        worker.run_forever()


if __name__ == "__main__":
    main()
