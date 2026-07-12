import sys, pathlib, subprocess, json, time
# ensure project root on sys.path
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from backend.config import WSL_DEFAULT_DISTRO, WSL_DEFAULT_USER

OUT = pathlib.Path(__file__).resolve().parent / 'wsl_sync_check.out'
cmd = [
    'wsl.exe',
    '-d', WSL_DEFAULT_DISTRO,
    '-u', WSL_DEFAULT_USER,
    '-e', 'bash',
    '-lc',
    'echo hello; pwd'
]
result = {
    'cmd': cmd,
    'timestamp': time.time(),
}
try:
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
    result.update({
        'returncode': proc.returncode,
        'stdout': proc.stdout,
        'stderr': proc.stderr,
    })
except Exception as e:
    result.update({'error': str(e)})

with open(OUT, 'w', encoding='utf-8') as f:
    json.dump(result, f, ensure_ascii=False, indent=2)

print('Wrote result to', OUT)
