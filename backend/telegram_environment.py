"""Telegram gateway-backed environment for agent sensory I/O.

Provides a lightweight TelegramGateway that connects to a websocket gateway,
appends incoming messages to a sensory buffer, and exposes `send_message(text)`.

This module is intentionally simple and keeps a synchronous `send_message`
helper (uses a subprocess CLI fallback) while the websocket connection
runs in an asyncio background task.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import threading
import time
from typing import Callable, List, Dict, Optional

try:
    import websockets
except Exception:
    websockets = None  # graceful fallback if library missing


class TelegramGateway:
    def __init__(
        self,
        gateway_url: str = "ws://127.0.0.1:18789",
        token: str = "32f03f7659688e6cf12c85a05b0196415ca7d9da028fbf32",
        chat_id: int = 713919835,
    ):
        self.url = gateway_url
        self.token = token
        self.chat_id = chat_id
        self.ws = None
        self._listen_task: Optional[asyncio.Task] = None
        self.message_callback: Optional[Callable[[Dict], None]] = None
        self._connected_event = threading.Event()
        self._loop = None
        self._loop_thread = None

    def start_background_loop(self):
        if self._loop and self._loop.is_running():
            return

        def _run_loop(loop):
            asyncio.set_event_loop(loop)
            loop.run_forever()

        self._loop = asyncio.new_event_loop()
        t = threading.Thread(target=_run_loop, args=(self._loop,), daemon=True)
        t.start()
        self._loop_thread = t

    async def connect(self):
        if websockets is None:
            raise RuntimeError("websockets library not available; install with `pip install websockets`")

        # connect and authenticate
        self.ws = await websockets.connect(self.url)
        try:
            await self.ws.send(json.dumps({"type": "auth", "token": self.token}))
        except Exception as exc:
            print("TelegramGateway: failed to send auth message:", exc, file=sys.stderr)
        # try to read a single auth response for diagnostics (non-blocking with timeout)
        try:
            resp = await asyncio.wait_for(self.ws.recv(), timeout=3.0)
            try:
                data = json.loads(resp)
                # optional: check for auth acknowledgment
            except Exception:
                print("TelegramGateway: non-JSON auth response:", repr(resp)[:400], file=sys.stderr)
        except asyncio.TimeoutError:
            # no immediate response; proceed and let _listen handle incoming messages
            pass
        except Exception as exc:
            print("TelegramGateway: error receiving auth response:", exc, file=sys.stderr)

        # start listener
        self._listen_task = asyncio.create_task(self._listen())
        self._connected_event.set()

    async def _listen(self):
        try:
            async for msg in self.ws:
                try:
                    data = json.loads(msg)
                except Exception:
                    # log non-JSON payloads for easier debugging
                    try:
                        import sys as _sys
                        print("TelegramGateway: received non-JSON message:", repr(msg)[:400], file=_sys.stderr)
                    except Exception:
                        pass
                    continue
                if data.get("type") == "message" and self.message_callback:
                    payload = data.get("payload", {})
                    # avoid looping on agent-sent messages
                    if isinstance(payload.get("text"), str) and payload.get("text").startswith("[Agent]"):
                        continue
                    try:
                        self.message_callback(payload)
                    except Exception:
                        pass
        except Exception:
            # connection error or closed
            pass

    def start(self):
        # start the background loop and schedule connect
        self.start_background_loop()
        if self._loop:
            try:
                asyncio.run_coroutine_threadsafe(self.connect(), self._loop)
            except Exception:
                pass

    def stop(self):
        # cancel listen task and stop loop
        try:
            if self._listen_task:
                self._listen_task.cancel()
        except Exception:
            pass
        try:
            if self.ws:
                asyncio.run_coroutine_threadsafe(self.ws.close(), self._loop)
        except Exception:
            pass
        try:
            if self._loop:
                self._loop.call_soon_threadsafe(self._loop.stop)
        except Exception:
            pass

    def send_message(self, text: str, via_cli: bool = True, chat_id: Optional[int] = None) -> bool:
        """Send message to Telegram.

        Primary attempt is a CLI call to `openclaw` (user-provided example).
        If `via_cli` is False or the CLI call fails, attempt to send via WebSocket RPC
        if connected.

        Returns True on best-effort success (exit code 0 or websocket send ok).
        """
        full_text = f"[Agent] {text}"
        target_chat = chat_id or self.chat_id

        if via_cli:
            try:
                subprocess.run([
                    "openclaw",
                    "agent",
                    "--to",
                    f"telegram:{target_chat}",
                    "--message",
                    full_text,
                    "--deliver",
                ], check=True)
                return True
            except Exception:
                # fall through to websocket attempt
                pass

        # Try websocket RPC if available
        if self.ws and self._loop and self._loop.is_running():
            payload = {"type": "send", "token": self.token, "payload": {"chat_id": target_chat, "text": full_text}}
            try:
                asyncio.run_coroutine_threadsafe(self.ws.send(json.dumps(payload)), self._loop)
                return True
            except Exception:
                return False

        return False


class TelegramGatewayEnvironment:
    """Environment adapter that exposes a simple sensory buffer and send_message API.

    This class provides a minimal synchronous-friendly API so agent code can
    treat it similarly to the previous `EnvironmentWorld` but for Telegram I/O.
    """

    def __init__(self, gateway_url: str = "ws://127.0.0.1:18789", token: str = "", chat_id: int = 0, mode: str = "act"):
        self.mode = mode
        self.gateway = TelegramGateway(gateway_url=gateway_url, token=token or self.gateway_default_token(), chat_id=chat_id)
        self.sensory_buffer: List[Dict] = []
        # small in-memory queue for arrived messages
        self._message_queue: List[Dict] = []

        # install callback
        def _cb(msg: Dict):
            self._message_queue.append(msg)
            self.sensory_buffer.append({"source": "telegram", "received_at": time.time(), "payload": msg})

        self.gateway.message_callback = _cb

    @staticmethod
    def gateway_default_token() -> str:
        return "32f03f7659688e6cf12c85a05b0196415ca7d9da028fbf32"

    def start(self):
        self.gateway.start()

    def stop(self):
        self.gateway.stop()

    def poll_messages(self, max_items: int = 10) -> List[Dict]:
        """Return up to `max_items` messages from the internal queue (FIFO)."""
        items = self._message_queue[:max_items]
        self._message_queue = self._message_queue[len(items):]
        return items

    def get_state(self) -> Dict[str, object]:
        """Return a minimal world state useful for agents.

        Keeps last N sensory messages available under `messages`.
        """
        return {
            "messages": self.sensory_buffer[-20:],
            "mode": getattr(self, "mode", "act"),
        }

    def build_prompt_context(
        self,
        iteration: int = 0,
        max_iterations: int = 0,
        task: str = "",
        active_nodes=None,
        unresolved_items=None,
        sleep_memory_buffer=None,
        last_outward_message: str = "",
        last_sleep_summary: str = "",
        last_metrics: Dict[str, object] = None,
        persistent_memory: Dict[str, object] = None,
    ) -> str:
        """Compatibility shim: produce a short textual block describing
        the Telegram environment state to include in agent prompts.
        """
        active_nodes = active_nodes or []
        unresolved_items = unresolved_items or []
        sleep_memory_buffer = sleep_memory_buffer or []
        last_metrics = last_metrics or {}
        persistent_memory = persistent_memory or {}

        msgs = self.sensory_buffer[-6:]
        messages_block = "\n".join(
            f"- [{time.strftime('%H:%M:%S', time.localtime(m.get('received_at', time.time())))}] {m.get('payload', {}).get('text', '')}" 
            for m in msgs if isinstance(m, dict)
        ) or "- no recent telegram messages"

        return (
            f"[ENVIRONMENT]\n"
            f"mode: {getattr(self, 'mode', 'act')}\n"
            f"last_outward: {last_outward_message or 'none'}\n"
            f"last_sleep_summary: {last_sleep_summary or 'none'}\n"
            f"recent_messages:\n{messages_block}\n"
            f"[/ENVIRONMENT]"
        )

    def send_message(self, text: str, via_cli: bool = True) -> bool:
        return self.gateway.send_message(text, via_cli=via_cli)
    
    def send_message(self, text: str, via_cli: bool = True, chat_id: Optional[int] = None) -> bool:
        """Send a message, optionally overriding the default chat_id."""
        return self.gateway.send_message(text, via_cli=via_cli, chat_id=chat_id)


# Backwards-compatibility convenience name
TelegramGatewayEnvironment.__name__ = "EnvironmentWorld"


# --- Compatibility shims for the older EnvironmentWorld API ---
def _env_get_status(self, last_result: str = ""):
    return {
        "mode": getattr(self, "mode", "act"),
        "affordances": [],
        "last_result": last_result,
        "wsl_distro": None,
        "wsl_user": None,
        "wsl_cwd": None,
        "last_command": None,
    }


def _env_set_command_complete_callback(self, cb):
    # Telegram environment does not execute shell commands; keep callback for compatibility.
    setattr(self, "_command_complete_callback", cb)


def _env_set_command_update_callback(self, cb):
    setattr(self, "_command_update_callback", cb)


# Attach compatibility methods to class
setattr(TelegramGatewayEnvironment, "get_status", _env_get_status)
setattr(TelegramGatewayEnvironment, "set_command_complete_callback", _env_set_command_complete_callback)
setattr(TelegramGatewayEnvironment, "set_command_update_callback", _env_set_command_update_callback)
