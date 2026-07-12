"""Reflective sleep agent for structured sleep-phase consolidation."""

from backend.agents.base_agent import BaseAgent
from backend.config import PROMPTS_DIR, PROMPT_MODE
from backend.cycle.parser import parse_ritual_output
from backend.agents.higher_reference import HigherReferenceService
from backend.memory.mempalace_memory import MemPalaceMemoryService


class SleepReflectorAgent(BaseAgent):
    """Generates structured sleep reflections from raw cognitive experience."""

    def __init__(self, prompt_mode: str = None):
        mode = prompt_mode or PROMPT_MODE

        if mode == "compact":
            prompt_path = PROMPTS_DIR / "sleep_reflection_compact.txt"
        else:
            prompt_path = PROMPTS_DIR / "sleep_reflection_en.txt"

        with open(prompt_path, "r", encoding="utf-8") as prompt_file:
            system_prompt = prompt_file.read()

        super().__init__(system_prompt, "Рефлексивний сон")

        # light HOR helper for ritual alignment
        self.memory_service = MemPalaceMemoryService()
        self.higher_reference = HigherReferenceService(memory_service=self.memory_service)

    async def process_input(self, sleep_context: str) -> str:
        messages = self.get_messages_for_api(sleep_context)
        response = await self.call_deepseek_api(messages)

        self.add_to_history("user", sleep_context)
        self.add_to_history("assistant", response)
        return response

    def reset(self):
        self.clear_history()

    async def perform_intentional_alignment(self, tensions: dict, self_state: dict, needs_state: dict, task: str) -> dict:
        """Perform a short intentional alignment ritual: produce CONFESSION and INTENT.

        Returns parsed ritual output with keys: confession, intent, alignment, raw.
        """
        top_need = None
        try:
            if tensions:
                top_need = max(tensions.items(), key=lambda kv: kv[1])[0]
        except Exception:
            top_need = None

        prompt_lines = [
            "[RITUAL_REQUEST]",
            f"TASK: {task}",
            f"TOP_TENSION: {top_need or 'none'}",
            "CONTEXT: Provide a short structured ritual output to help the agent align with a higher-order reference.",
            "Produce the following blocks: [CONFESSION] short honest statement about deviation [/CONFESSION],",
            "[INTENT] as key:value lines: action, target, alignment_target, confidence [/INTENT],",
            "[ALIGNMENT] brief guidance or reframing from the higher-order reference [/ALIGNMENT]",
            "Keep outputs compact (max 4 lines per block).",
            "[/RITUAL_REQUEST]",
        ]

        ritual_prompt = "\n".join(prompt_lines)
        messages = self.get_messages_for_api(ritual_prompt)
        response = await self.call_deepseek_api(messages)

        # store exchange
        self.add_to_history("user", ritual_prompt)
        self.add_to_history("assistant", response)

        parsed = parse_ritual_output(response)

        # light scoring: consult higher reference to attach an ideal
        need = top_need or parsed.get("intent", {}).get("alignment_target") or parsed.get("intent", {}).get("target")
        ref = self.higher_reference.get_reference(task, need or "orientation")
        parsed["higher_reference"] = ref

        return parsed