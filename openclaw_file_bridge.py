"""
FileBridge: simple file-based bridge for sending JSON commands to OpenClaw.

Usage:
    bridge = FileBridge("./openclaw_bridge")
    cmd = {"command":"analyze_file","params":{"path":"C:/..."},"context":"..."}
    meta = bridge.send_command(cmd, wait_for_response=True, timeout=30)

Design:
- Commands written to `base/commands/<uuid>.json`
- Agent writes response to `base/responses/<uuid>.response.json`
- Uses atomic write (temp -> rename) to avoid partial reads
"""
from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Dict, Optional


class FileBridge:
    def __init__(self, base_path: str = "openclaw_bridge"):
        self.base = Path(base_path)
        self.commands = self.base / "commands"
        self.responses = self.base / "responses"
        for p in (self.base, self.commands, self.responses):
            p.mkdir(parents=True, exist_ok=True)

    def _atomic_write(self, path: Path, data: str):
        tmp = path.with_suffix(path.suffix + ".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        tmp.replace(path)

    def send_command(self, payload: Dict, command_id: Optional[str] = None, wait_for_response: bool = False, timeout: int = 30) -> Optional[Dict]:
        """Send a command as JSON. Optionally wait for response file.

        Returns response dict if wait_for_response True and response arrives within timeout.
        """
        cid = command_id or str(uuid.uuid4())
        cmd_path = self.commands / f"{cid}.json"
        resp_path = self.responses / f"{cid}.response.json"

        payload_with_meta = {"id": cid, "ts": int(time.time()), "payload": payload}
        self._atomic_write(cmd_path, json.dumps(payload_with_meta, ensure_ascii=False, indent=2))

        if not wait_for_response:
            return None

        deadline = time.time() + timeout
        while time.time() < deadline:
            if resp_path.exists():
                try:
                    with resp_path.open("r", encoding="utf-8") as f:
                        return json.load(f)
                except Exception:
                    return {"error": "failed to parse response"}
            time.sleep(0.5)
        return {"error": "timeout", "command_id": cid}

    def read_pending_commands(self, limit: int = 100):
        files = sorted(self.commands.glob("*.json"))[:limit]
        results = []
        for f in files:
            try:
                with f.open("r", encoding="utf-8") as fh:
                    results.append((f, json.load(fh)))
            except Exception:
                continue
        return results

    def write_response(self, command_id: str, response: Dict):
        resp_path = self.responses / f"{command_id}.response.json"
        self._atomic_write(resp_path, json.dumps(response, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    # quick manual test
    b = FileBridge()
    r = b.send_command({"command": "test", "params": {}}, wait_for_response=False)
    print("sent ->", r)
