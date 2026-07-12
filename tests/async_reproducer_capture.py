import time, json, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from backend.environment_world import EnvironmentWorld
OUT = pathlib.Path(__file__).resolve().parent / 'async_reproducer.out'
if OUT.exists():
    OUT.unlink()

env = EnvironmentWorld(mode='act')

def cb(update):
    try:
        with open(OUT, 'a', encoding='utf-8') as f:
            f.write(json.dumps(update, ensure_ascii=False) + "\n")
    except Exception:
        pass

env.set_command_complete_callback(cb)
cmds = [
    'echo "Testing console..."',
    'ls -la backend/',
]
for c in cmds:
    env._start_execute_wsl_command(c)
    time.sleep(0.6)

start = time.time()
while (env.command_task and not env.command_task.done()) or env._command_queue:
    if time.time() - start > 90:
        break
    time.sleep(0.2)

print('Wrote async updates to', OUT)
