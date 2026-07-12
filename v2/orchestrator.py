"""
AgentOrchestrator — runs one agent instance in an async loop.

One instance per agent_id. Shared resources (palace, sleep_reflector)
are passed in at construction time so N orchestrators share them.

Lifecycle:
  init() → run() → [tick → tick → ... → sleep → tick → ...]
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from config import (
    MISSION_FILE,
    PALACE_RECALL_TOP_K,
    TEMPERATURE_BASE,
    TEMPERATURE_STEP,
    TICKS_BEFORE_SLEEP,
)
from agent.core import CognitiveAgent, TickResult
from agent.sleep import SleepReflector
from env.bash_tool import BashSession
from env.opencode_tool import run_opencode
from env.tools import parse_tool_call
from memory.scratch import ScratchMemory
from memory.palace import MemPalace

log = logging.getLogger(__name__)


@dataclass
class AgentEvent:
    """Emitted on each significant action — streamed to dashboard."""
    agent_id: str
    tick: int
    event_type: str          # tick_start | thought | tool_call | tool_result | sleep_start | sleep_end | error | outward
    tool_name: Optional[str] = None
    tool_args: Optional[Dict] = None
    content: str = ""
    ts: float = field(default_factory=time.time)


# Diverge agents by giving each a different starting focus
_FOCUS_HINTS = [
    "Prioritize finding and using free data APIs.",
    "Focus on automation scripts and tooling.",
    "Explore trading strategies and backtest frameworks.",
    "Look for opportunities in data aggregation and reselling.",
    "Focus on building reusable Python libraries.",
    "Explore web scraping and public dataset collection.",
    "Focus on crypto on-chain analytics.",
    "Build CLI tools that could be monetized.",
    "Investigate arbitrage and market inefficiencies.",
    "Focus on writing and publishing technical content.",
]


class AgentOrchestrator:
    """Runs a single agent's cognitive loop."""

    def __init__(
        self,
        agent_id: str,
        palace: MemPalace,
        index: int = 0,
        on_event: Optional[Callable[[AgentEvent], None]] = None,
    ):
        self.agent_id = agent_id
        self.palace = palace
        self.index = index
        self.on_event = on_event or (lambda e: None)

        temperature = TEMPERATURE_BASE + index * TEMPERATURE_STEP
        focus = _FOCUS_HINTS[index % len(_FOCUS_HINTS)]

        self.agent = CognitiveAgent(agent_id, temperature=temperature)
        self.sleep_reflector = SleepReflector()
        self.scratch = ScratchMemory(agent_id)
        self.bash = BashSession(agent_id)

        self.tick_count = 0
        self.sleep_count = 0
        self.last_outward = ""
        self.status = "idle"   # idle | running | sleeping | stopped
        self._stop_event = asyncio.Event()
        self._focus = focus

        # Loop detection
        self._recent_actions: list[str] = []   # last 5 tool names called
        self._loop_count = 0                   # consecutive repeated actions

    # ── Public API ──────────────────────────────────────────────────────────

    async def init(self):
        """Load mission, init bash workspace, set up system prompt."""
        mission = self._load_mission()
        self.agent.init_prompt(mission=mission, focus_hint=self._focus)
        await self.bash.init()

    async def run(self):
        """Main loop. Runs until stop() is called."""
        await self.init()
        self.status = "running"
        log.info(f"[{self.agent_id}] started (temperature={self.agent.temperature:.2f})")

        try:
            while not self._stop_event.is_set():
                await self._tick()

                if self._should_sleep():
                    await self._sleep_cycle()

                # Small yield to allow other coroutines to run
                await asyncio.sleep(0.1)
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            log.error(f"[{self.agent_id}] crashed: {exc}", exc_info=True)
            self._emit(AgentEvent(self.agent_id, self.tick_count, "error", content=str(exc)))
        finally:
            self.status = "stopped"
            log.info(f"[{self.agent_id}] stopped after {self.tick_count} ticks")

    def stop(self):
        self._stop_event.set()

    def state(self) -> Dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "status": self.status,
            "tick": self.tick_count,
            "sleep_count": self.sleep_count,
            "last_outward": self.last_outward,
            "scratch_count": self.scratch.count(),
            "focus": self._focus,
            "temperature": self.agent.temperature,
        }

    # ── Private ─────────────────────────────────────────────────────────────

    async def _tick(self):
        self.tick_count += 1
        self._emit(AgentEvent(self.agent_id, self.tick_count, "tick_start"))

        context = await self._build_context()

        try:
            result: TickResult = await self.agent.tick(context)
        except Exception as exc:
            log.warning(f"[{self.agent_id}] API error: {exc}")
            self._emit(AgentEvent(self.agent_id, self.tick_count, "error", content=str(exc)))
            await asyncio.sleep(5)
            return

        if result.thought:
            self._emit(AgentEvent(self.agent_id, self.tick_count, "thought", content=result.thought))
            self.scratch.scribble(self.tick_count, f"thought: {result.thought[:300]}")

        for tc in result.tool_calls:
            self._emit(AgentEvent(
                self.agent_id, self.tick_count, "tool_call",
                tool_name=tc.name, tool_args=tc.args,
            ))
            tool_result = await self._execute_tool(tc.name, tc.args)
            self.agent.record_tool_result(tc.id, tool_result)
            self._emit(AgentEvent(
                self.agent_id, self.tick_count, "tool_result",
                tool_name=tc.name, content=tool_result[:500],
            ))
            self._update_loop_detection(tc.name, tc.args)

    async def _execute_tool(self, name: str, args: Dict) -> str:
        try:
            if name == "bash":
                result = await self.bash.run(args["cmd"], timeout=args.get("timeout", 60))
                self.scratch.scribble(self.tick_count, f"bash: {args['cmd'][:100]} → {result[:200]}")
                return result

            elif name == "opencode":
                result = await run_opencode(args["task"])
                self.scratch.scribble(self.tick_count, f"opencode: {args['task'][:100]} → {result[:200]}")
                return result

            elif name == "read_file":
                result = await self.bash.run(f"cat '{args['path']}'")
                return result

            elif name == "write_file":
                path = args["path"].replace("'", "\\'")
                content_escaped = args["content"].replace("'", "'\\''")
                result = await self.bash.run(f"mkdir -p $(dirname '{path}') && cat > '{path}' << 'HEREDOC'\n{args['content']}\nHEREDOC")
                return result or f"[written {len(args['content'])} bytes to {args['path']}]"

            elif name == "memory_save":
                self.palace.save(
                    agent_id=self.agent_id,
                    key=args["key"],
                    content=args["content"],
                    tags=args.get("tags", []),
                    score=float(args.get("score", 1.0)),
                )
                self.scratch.scribble(self.tick_count, f"memory_save: {args['key']}")
                return f"[saved to palace: {args['key']}]"

            elif name == "memory_recall":
                result = self.palace.search(args["query"])
                return result

            elif name == "outward":
                self.last_outward = args["message"]
                self.scratch.scribble(self.tick_count, f"outward({args['type']}): {args['message'][:200]}")
                self._emit(AgentEvent(
                    self.agent_id, self.tick_count, "outward",
                    content=args["message"],
                ))
                return f"[outward sent: {args['type']}]"

            elif name == "sleep":
                # Agent requested sleep manually
                self.scratch.scribble(self.tick_count, f"sleep_request: {args.get('reason', '')}")
                # Will be picked up by _should_sleep() or trigger immediately
                self._force_sleep = True
                return "[sleep scheduled]"

            else:
                return f"[unknown tool: {name}]"

        except Exception as exc:
            log.warning(f"[{self.agent_id}] tool {name} error: {exc}")
            return f"[{name} ERROR: {exc}]"

    async def _sleep_cycle(self):
        self.status = "sleeping"
        self._force_sleep = False
        self._emit(AgentEvent(self.agent_id, self.tick_count, "sleep_start",
                              content=f"sleep #{self.sleep_count + 1}"))

        scratch_dump = self.scratch.dump_all()
        palace_sample = self.palace.search("", top_k=20)

        entries = await self.sleep_reflector.consolidate(
            agent_id=self.agent_id,
            scratch_dump=scratch_dump,
            palace_sample=palace_sample,
        )

        for entry in entries:
            self.palace.save(
                agent_id=self.agent_id,
                key=entry["key"],
                content=entry["content"],
                tags=entry.get("tags", []),
                score=entry.get("score", 1.0),
            )

        self.scratch.clear()
        self.agent.reset_history()
        self.sleep_count += 1
        self.status = "running"

        self._emit(AgentEvent(
            self.agent_id, self.tick_count, "sleep_end",
            content=f"consolidated {len(entries)} entries",
        ))

    def _should_sleep(self) -> bool:
        if getattr(self, "_force_sleep", False):
            return True
        return self.tick_count > 0 and self.tick_count % TICKS_BEFORE_SLEEP == 0

    def _update_loop_detection(self, tool_name: str, args: dict):
        """Track repeated actions. Inject a warning into scratch after 4 identical calls."""
        # Key = tool + first arg value
        first_arg = next(iter(args.values()), "") if args else ""
        key = f"{tool_name}:{str(first_arg)[:60]}"
        self._recent_actions.append(key)
        if len(self._recent_actions) > 6:
            self._recent_actions.pop(0)
        # Check if last 4 actions are identical
        if len(self._recent_actions) >= 4 and len(set(self._recent_actions[-4:])) == 1:
            self._loop_count += 1
            warning = (
                f"[LOOP_ALERT] Same action repeated {self._loop_count * 4}x: {key}. "
                "PIVOT — try a completely different approach."
            )
            self.scratch.scribble(self.tick_count, warning)
            self.agent.record_tool_result("loop_alert", warning)
        else:
            self._loop_count = 0

    async def _build_context(self) -> str:
        scratch_recent = self.scratch.recall_recent(top_k=8)
        palace_recall = self.palace.search(
            self._last_thought_keywords(), top_k=PALACE_RECALL_TOP_K
        )
        env_snapshot = await self.bash.snapshot()
        return (
            f"TICK: {self.tick_count} | SLEEP_CYCLES: {self.sleep_count}\n\n"
            f"WORKSPACE (~/agents/shared/):\n{env_snapshot}\n\n"
            f"RECENT_SCRATCH:\n{scratch_recent}\n\n"
            f"PALACE_RECALL:\n{palace_recall}\n\n"
            f"LAST_OUTWARD: {self.last_outward or 'none'}\n"
        )

    def _last_thought_keywords(self) -> str:
        """Extract keywords from recent scratch for palace search."""
        recent = self.scratch.recall_recent(top_k=3)
        # Use last 100 chars as a rough query
        return recent[-100:] if recent else ""

    def _load_mission(self) -> str:
        if MISSION_FILE.exists():
            return MISSION_FILE.read_text(encoding="utf-8").strip()
        return "No mission file found. Explore and build useful tools."

    def _emit(self, event: AgentEvent):
        try:
            self.on_event(event)
        except Exception:
            pass
