"""
CLI entry point — run agents directly in the terminal.

Usage:
  python cli.py              # 1 agent, live output
  python cli.py --n 3        # 3 agents in parallel
  python cli.py --n 1 --ticks 50  # stop after 50 ticks
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys

# Ensure project root is on the path when called directly
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))

from memory.db import init_db
from memory.palace import MemPalace
from orchestrator import AgentOrchestrator, AgentEvent

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-5s %(message)s",
    datefmt="%H:%M:%S",
)


def _print_event(ev: AgentEvent):
    icon = {
        "tick_start":  None,
        "thought":     "💭",
        "tool_call":   "▶",
        "tool_result": "  ↳",
        "sleep_start": "😴",
        "sleep_end":   "⚡",
        "outward":     "📤",
        "error":       "⚠",
    }.get(ev.event_type)

    if icon is None:
        return

    if ev.event_type == "tool_call":
        import json
        args_str = json.dumps(ev.tool_args or {})[:120]
        line = f"{icon} [{ev.agent_id} t={ev.tick}] {ev.tool_name}({args_str})"
    else:
        line = f"{icon} [{ev.agent_id} t={ev.tick}] {ev.content[:200]}"

    print(line, flush=True)


async def _run_cli(n: int, max_ticks: int | None):
    init_db()
    palace = MemPalace()

    orchestrators = [
        AgentOrchestrator(
            agent_id=f"agent_{i}",
            palace=palace,
            index=i,
            on_event=_print_event,
        )
        for i in range(n)
    ]

    if max_ticks:
        # Wrap each run() with a tick limit
        async def run_limited(orch: AgentOrchestrator):
            orig_tick = orch._tick
            async def limited_tick():
                if orch.tick_count >= max_ticks:
                    orch.stop()
                    return
                await orig_tick()
            orch._tick = limited_tick
            await orch.run()

        tasks = [asyncio.create_task(run_limited(o)) for o in orchestrators]
    else:
        tasks = [asyncio.create_task(o.run()) for o in orchestrators]

    print(f"[cli] starting {n} agent(s) — Ctrl+C to stop\n")
    try:
        await asyncio.gather(*tasks)
    except asyncio.CancelledError:
        pass
    except KeyboardInterrupt:
        pass
    finally:
        for o in orchestrators:
            o.stop()
        await asyncio.gather(*tasks, return_exceptions=True)
        print("\n[cli] stopped")


def main():
    p = argparse.ArgumentParser(description="Agent System v2 CLI")
    p.add_argument("--n", type=int, default=1, help="Number of agents (default 1)")
    p.add_argument("--ticks", type=int, default=None, help="Stop after N ticks per agent")
    args = p.parse_args()

    asyncio.run(_run_cli(args.n, args.ticks))


if __name__ == "__main__":
    main()
