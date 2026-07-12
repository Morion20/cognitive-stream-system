"""
Web server entry point.

Usage:
  python run.py             # start at http://127.0.0.1:8000
  python run.py --port 9000
  python run.py --dev       # enable uvicorn --reload
"""
from __future__ import annotations

import argparse
import socket
import sys
from pathlib import Path

# Ensure project root on path
sys.path.insert(0, str(Path(__file__).parent))


def find_port(host: str, preferred: int, attempts: int = 20) -> int:
    for port in range(preferred, preferred + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((host, port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"No free port found near {preferred}")


def main():
    from config import SERVER_HOST, SERVER_PORT

    p = argparse.ArgumentParser(description="Agent System v2 Web Server")
    p.add_argument("--host", default=SERVER_HOST)
    p.add_argument("--port", type=int, default=SERVER_PORT)
    p.add_argument("--dev", action="store_true", help="Enable auto-reload")
    args = p.parse_args()

    port = find_port(args.host, args.port)
    if port != args.port:
        print(f"[run] port {args.port} busy — using {port}")

    print(f"[run] starting server at http://{args.host}:{port}")
    print(f"[run] dashboard → http://{args.host}:{port}/")
    print(f"[run] API       → http://{args.host}:{port}/api/status")
    print(f"[run] press Ctrl+C to stop\n")

    import uvicorn
    uvicorn.run(
        "server.app:app",
        host=args.host,
        port=port,
        reload=args.dev,
        log_level="info",
    )


if __name__ == "__main__":
    main()
