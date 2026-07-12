"""
AgentManager — global state: manages all running agent instances.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Callable, Dict, List, Optional

from memory.db import init_db
from memory.palace import MemPalace
from orchestrator import AgentOrchestrator, AgentEvent

log = logging.getLogger(__name__)


class AgentManager:
    """Singleton-like manager. Created once per server process."""

    def __init__(self):
        init_db()
        self.palace = MemPalace()
        self._agents: Dict[str, AgentOrchestrator] = {}
        self._tasks: Dict[str, asyncio.Task] = {}
        self._event_subscribers: List[Callable[[AgentEvent], None]] = []

    def subscribe(self, callback: Callable[[AgentEvent], None]):
        self._event_subscribers.append(callback)

    def unsubscribe(self, callback: Callable[[AgentEvent], None]):
        self._event_subscribers.discard(callback) if hasattr(self._event_subscribers, "discard") else None
        try:
            self._event_subscribers.remove(callback)
        except ValueError:
            pass

    def _broadcast(self, event: AgentEvent):
        for cb in list(self._event_subscribers):
            try:
                cb(event)
            except Exception:
                pass

    async def start(self, n: int) -> List[str]:
        """Start n agents. Returns list of agent_ids."""
        if self._agents:
            await self.stop_all()

        agent_ids = []
        for i in range(n):
            aid = f"agent_{i}"
            orch = AgentOrchestrator(
                agent_id=aid,
                palace=self.palace,
                index=i,
                on_event=self._broadcast,
            )
            self._agents[aid] = orch
            self._tasks[aid] = asyncio.create_task(orch.run(), name=aid)
            agent_ids.append(aid)
            log.info(f"[manager] started {aid}")

        return agent_ids

    async def stop_all(self):
        for orch in self._agents.values():
            orch.stop()
        for task in self._tasks.values():
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks.values(), return_exceptions=True)
        self._agents.clear()
        self._tasks.clear()
        log.info("[manager] all agents stopped")

    def agent_states(self) -> List[dict]:
        return [a.state() for a in self._agents.values()]

    def is_running(self) -> bool:
        return bool(self._agents)

    def count(self) -> int:
        return len(self._agents)


# Module-level singleton — imported by routes and ws
manager = AgentManager()
