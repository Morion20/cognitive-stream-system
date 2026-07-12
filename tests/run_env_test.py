import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.environment_world import EnvironmentWorld

w = EnvironmentWorld(mode='act')
print('wslsuccess:', w._execute_wsl_command('pwd')['summary'])
print('non-zero:', w._execute_wsl_command('ls nonexistentfile')['summary'])
res = w._execute_wsl_command('sleep 65 && echo done')
print('timeout summary:', res['summary'])
print('formatted first lines:', res['formatted'].splitlines()[:12])
