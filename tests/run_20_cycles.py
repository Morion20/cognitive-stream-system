import asyncio
import logging
import re
import sys
from pathlib import Path

# Ensure project root is on sys.path for test imports
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.cycle.orchestrator import AgentOrchestrator


class DummyAgent:
    def __init__(self):
        self.counter = 0

    def reset(self):
        self.counter = 0

    async def process_input(self, prompt: str) -> str:
        # extract tick number from prompt
        m = re.search(r"TICK:\s*(\d+)/(\d+)", prompt)
        n = int(m.group(1)) if m else (self.counter + 1)
        self.counter = n
        # rotate affordances to exercise environment but avoid shell execution
        if n % 4 == 1:
            target = "inspect_runtime"
        elif n % 4 == 2:
            target = "inspect_recent_files"
        elif n % 4 == 3:
            target = "inspect_persistent_memory"
        else:
            target = "inspect_unresolved"

        return (
            f"[THOUGHT]Tick {n}: probing {target}[/THOUGHT]\n"
            "[ACTION]\n"
            "action: ACT\n"
            f"target: {target}\n"
            "mode: act\n"
            "command: \n"
            "[/ACTION]"
        )


async def main():
    log_dir = Path("logs")
    log_dir.mkdir(exist_ok=True)
    logging.basicConfig(
        filename=str(log_dir / "full_run.log"),
        level=logging.DEBUG,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    logging.getLogger().addHandler(logging.StreamHandler())

    orch = AgentOrchestrator()
    # replace heavy components with dummy for deterministic test
    orch.cognitive_agent = DummyAgent()

    # run 20 iterations
    result = await orch.start_cycle("Full run test", max_iterations=20)

    print("Run complete. iterations=", result.get("iterations"))
    print("Logs: logs/full_run.log")


if __name__ == "__main__":
    asyncio.run(main())
