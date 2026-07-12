import sys, pathlib, json
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from backend.environment_world import EnvironmentWorld
OUT = pathlib.Path(__file__).resolve().parent / 'env_execute_check.out'

env = EnvironmentWorld(mode='act')
res = env._execute_wsl_command('echo async-check; pwd')
with open(OUT, 'w', encoding='utf-8') as f:
    json.dump(res, f, ensure_ascii=False, indent=2)
print('Wrote', OUT)
