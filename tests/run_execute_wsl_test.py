import time
import json
import sys
from pathlib import Path

# Ensure project root is on sys.path for imports when run from tests/
project_root = str(Path(__file__).resolve().parents[1])
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from backend.environment_world import EnvironmentWorld


def cb(update):
    try:
        print("UPDATE:", json.dumps(update, ensure_ascii=False))
        sys.stdout.flush()
    except Exception:
        pass


if __name__ == "__main__":
    env = EnvironmentWorld(mode="act")
    env.set_command_complete_callback(cb)
    print("Starting WSL execute test: echo hi")
    sys.stdout.flush()
    res = env._start_execute_wsl_command("echo hi")
    print("LAUNCHED:", res)
    sys.stdout.flush()

    start = time.time()
    timeout = 90
    while env.command_status == "running" and (time.time() - start) < timeout:
        time.sleep(0.1)

    print("DONE status:", env.command_status)
    print("PENDING_OUTPUT:", json.dumps(env.pending_command_output or {}, ensure_ascii=False))
    sys.stdout.flush()
