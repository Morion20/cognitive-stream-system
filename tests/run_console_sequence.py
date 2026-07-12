import time
import json
import sys
from pathlib import Path

# ensure project root
project_root = str(Path(__file__).resolve().parents[1])
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from backend.environment_world import EnvironmentWorld


def cb(update):
    print("UPDATE:", json.dumps(update, ensure_ascii=False))
    sys.stdout.flush()


if __name__ == '__main__':
    env = EnvironmentWorld(mode='act')
    env.set_command_complete_callback(cb)

    cmds = [
        'echo "Testing console..." && ls -la backend/',
        'tail -5 backend/session_history.log',
        'python tests/run_env_test.py',
    ]

    for c in cmds:
        print('LAUNCH:', c)
        sys.stdout.flush()
        res = env._start_execute_wsl_command(c)
        print('LAUNCHED:', res)
        sys.stdout.flush()
        # give a short gap so commands can overlap/queue
        time.sleep(0.8)

    # wait until queue empty and no running task
    start = time.time()
    timeout = 120
    while (env.command_task and not env.command_task.done()) or env._command_queue:
        if time.time() - start > timeout:
            print('TIMEOUT waiting for commands')
            break
        time.sleep(0.2)

    print('FINAL status:', env.command_status)
    print('PENDING OUTPUT:', json.dumps(env.pending_command_output or {}, ensure_ascii=False))
