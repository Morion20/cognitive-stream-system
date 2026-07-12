import asyncio
import time
import json
import os
import sys
from pathlib import Path

# ensure project root is on sys.path for imports
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.environment_world import EnvironmentWorld
from backend.cycle.orchestrator import AgentOrchestrator
from backend.config import SESSION_STATE_FILE

HISTORY_LOG = SESSION_STATE_FILE.with_name("session_history.log")

async def run_wsl_test():
    env = EnvironmentWorld(mode="act")
    print("=== WSL Retry/Fallback Test ===")
    # This command sleeps longer than the 20s timeout to force timeout and fallback
    cmd = "sleep 30 && echo done"
    res = env._execute_wsl_command(cmd)
    print("Summary:", res.get("summary"))
    if "FALLBACK_RECENT_FILES" in (res.get("formatted") or ""):
        print("Fallback triggered: [FALLBACK_RECENT_FILES] present")
    else:
        print("No fallback block detected; formatted starts with:\n", (res.get("formatted") or "")[:200])
    print()

async def run_persist_test():
    print("=== Debounce + Append-Log Test ===")
    orch = AgentOrchestrator()
    # Ensure clean initial files
    try:
        if SESSION_STATE_FILE.exists():
            mtime_before = SESSION_STATE_FILE.stat().st_mtime
        else:
            mtime_before = None
    except Exception:
        mtime_before = None

    # Trigger two quick events
    await orch._record_event(1, "TestAgent", "first output", {"event_kind": "test", "parsed": {}})
    # short sleep less than debounce
    await asyncio.sleep(0.3)
    await orch._record_event(2, "TestAgent", "second output", {"event_kind": "test", "parsed": {}})

    # Check files
    print("session_state.json exists:", SESSION_STATE_FILE.exists())
    if SESSION_STATE_FILE.exists():
        print("session_state.json mtime:", SESSION_STATE_FILE.stat().st_mtime)
    print("session_history.log exists:", HISTORY_LOG.exists())
    if HISTORY_LOG.exists():
        lines = HISTORY_LOG.read_text(encoding='utf-8', errors='replace').strip().splitlines()
        print("session_history.log lines:", len(lines))
        print("Last line:", lines[-1][:200])
    print()

async def main():
    await run_wsl_test()
    await run_persist_test()

if __name__ == '__main__':
    asyncio.run(main())
