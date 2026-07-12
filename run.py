"""
Скрипт для запуску Cognitive Stream системи
"""
import socket
import sys
import subprocess
import os
import time
from pathlib import Path


DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
PORT_SEARCH_LIMIT = 20


def find_available_port(host: str, preferred_port: int, attempts: int = PORT_SEARCH_LIMIT) -> int:
    """Знайти перший вільний порт, починаючи з preferred_port."""
    for port in range(preferred_port, preferred_port + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((host, port))
                return port
            except OSError:
                continue

    raise RuntimeError(
        f"Не вдалося знайти вільний порт у діапазоні {preferred_port}-{preferred_port + attempts - 1}."
    )


def main():
    """Запустити FastAPI сервер"""
    backend_dir = Path(__file__).parent / "backend"
    port = find_available_port(DEFAULT_HOST, DEFAULT_PORT)
    port_changed = port != DEFAULT_PORT
    
    print("🚀 Запуск Cognitive Stream System...")
    print(f"📂 Backend: {backend_dir}")
    if port_changed:
        print(f"⚠️ Порт {DEFAULT_PORT} зайнятий, використовую {port}")
    print(f"🌐 Server: http://{DEFAULT_HOST}:{port}")
    print(f"📡 WebSocket: ws://{DEFAULT_HOST}:{port}/ws")
    print("\nНатисніть Ctrl+C для зупинки\n")
    
    # (Telegram integration removed) Use file-based bridge by default.

    # ── Start bridge_worker (OpenClaw delegation) ──
    bridge_proc = None
    bridge_script = Path(__file__).parent / "bridge_worker.py"
    if bridge_script.exists():
        # Write bridge logs to a file so we can debug without pipe deadlocks
        bridge_log = Path(__file__).parent / "bridge_worker.log"
        log_fh = open(str(bridge_log), "a")
        log_fh.write(f"\n=== Bridge worker started at {time.strftime('%Y-%m-%d %H:%M:%S')} ===\n")
        log_fh.flush()
        bridge_proc = subprocess.Popen(
            [sys.executable, str(bridge_script), "--interval", "3"],
            stdout=log_fh, stderr=log_fh,
        )
        time.sleep(2)
        if bridge_proc.poll() is not None:
            print(f"❌ Bridge worker CRASHED (exit={bridge_proc.returncode}). Check bridge_worker.log")
            bridge_proc = None
        else:
            print(f"🔗 Bridge worker running (pid={bridge_proc.pid}). Logs → bridge_worker.log")

    # Запустити uvicorn (за замовчуванням) as a background process and open dashboard
    proc = None
    try:
        cmd = [
            sys.executable, "-m", "uvicorn",
            "backend.main:app",
            "--host", DEFAULT_HOST,
            "--port", str(port),
        ]
        # keep --reload when developing
        if "--dev" in sys.argv or "--reload" in sys.argv:
            cmd.append("--reload")

        proc = subprocess.Popen(cmd)
        print(f"Started server (pid={proc.pid}), opening dashboard...")
        try:
            import webbrowser

            webbrowser.open(f"http://{DEFAULT_HOST}:{port}")
        except Exception:
            pass

        print("Server running. Press Ctrl+C to stop.")
        # wait for server process to exit
        proc.wait()
    except KeyboardInterrupt:
        print("Stopping server...")
    finally:
        try:
            if proc and proc.poll() is None:
                proc.terminate()
        except Exception:
            pass
        try:
            if bridge_proc and bridge_proc.poll() is None:
                bridge_proc.terminate()
        except Exception:
            pass
        input("\nНатисніть Enter, щоб закрити консоль...")


if __name__ == "__main__":
    main()
