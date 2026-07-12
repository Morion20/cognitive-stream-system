import subprocess, json, time, pathlib, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from backend.config import WSL_DEFAULT_DISTRO, WSL_DEFAULT_USER
OUT = pathlib.Path(__file__).resolve().parent / 'wsl_env_probe.out'
results = {'timestamp': time.time(), 'checks': []}

commands = [
    (['wsl.exe', '-l', '-v'], 'list'),
    (['wsl.exe', '-d', WSL_DEFAULT_DISTRO, '-u', WSL_DEFAULT_USER, 'echo', 'hello'], 'echo_no_bash'),
]

for cmd, name in commands:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=12)
        results['checks'].append({
            'name': name,
            'cmd': cmd,
            'returncode': p.returncode,
            'stdout': p.stdout,
            'stderr': p.stderr,
        })
    except Exception as e:
        results['checks'].append({'name': name, 'cmd': cmd, 'error': str(e)})

with open(OUT, 'w', encoding='utf-8') as f:
    json.dump(results, f, ensure_ascii=False, indent=2)
print('Wrote', OUT)
