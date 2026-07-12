import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend.environment_world import EnvironmentWorld

w = EnvironmentWorld(mode='act')
print(w._observation_for_target(target='execute_wsl', command='echo hi')['summary'])
