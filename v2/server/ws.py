"""
WebSocket endpoint — streams AgentEvents to the dashboard in real time.

Connect to: ws://host:port/ws/stream

All agent events are broadcast to every connected client.
"""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import asdict
from typing import Set

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from orchestrator import AgentEvent
from server.manager import manager

log = logging.getLogger(__name__)
router = APIRouter()

_clients: Set[WebSocket] = set()


def _serialize(event: AgentEvent) -> str:
    d = {
        "agent_id": event.agent_id,
        "tick": event.tick,
        "type": event.event_type,
        "tool": event.tool_name,
        "args": event.tool_args,
        "content": event.content,
        "ts": event.ts,
    }
    return json.dumps(d, ensure_ascii=False)


def _on_event(event: AgentEvent):
    """Called from orchestrator threads — schedule a broadcast."""
    msg = _serialize(event)
    dead = set()
    for ws in list(_clients):
        try:
            # Use call_soon_threadsafe if needed, but since we're all asyncio:
            asyncio.get_event_loop().call_soon_threadsafe(
                asyncio.ensure_future, _send_to(ws, msg)
            )
        except Exception:
            dead.add(ws)
    _clients.difference_update(dead)


async def _send_to(ws: WebSocket, msg: str):
    try:
        await ws.send_text(msg)
    except Exception:
        _clients.discard(ws)


# Register broadcaster with manager
manager.subscribe(_on_event)


@router.websocket("/ws/stream")
async def ws_stream(websocket: WebSocket):
    await websocket.accept()
    _clients.add(websocket)
    log.info(f"[ws] client connected — total {len(_clients)}")
    try:
        # Send current agent states immediately on connect
        states = manager.agent_states()
        await websocket.send_text(json.dumps({"type": "init", "agents": states}))

        # Keep alive — wait for disconnect
        while True:
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=30)
            except asyncio.TimeoutError:
                await websocket.send_text(json.dumps({"type": "ping"}))
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        log.warning(f"[ws] client error: {exc}")
    finally:
        _clients.discard(websocket)
        log.info(f"[ws] client disconnected — total {len(_clients)}")
