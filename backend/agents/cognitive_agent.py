"""
Single-agent cognitive stream with structured output.
"""
from backend.agents.base_agent import BaseAgent
from backend.config import PROMPTS_DIR, PROMPT_MODE


class CognitiveAgent(BaseAgent):
    """Generates the next cognitive tick for the orchestrator."""

    def __init__(self, prompt_mode: str = None):
        mode = prompt_mode or PROMPT_MODE

        if mode == "compact":
            prompt_path = PROMPTS_DIR / "cognitive_system_compact.txt"
        else:
            prompt_path = PROMPTS_DIR / "cognitive_system_en.txt"

        with open(prompt_path, "r", encoding="utf-8") as prompt_file:
            system_prompt = prompt_file.read()

        super().__init__(system_prompt, "Когнітивний агент")
        self.tick_counter = 0

    async def process_input(self, cognitive_context: str) -> str:
        self.tick_counter += 1

        messages = self.get_messages_for_api(cognitive_context)
        response = await self.call_deepseek_api(messages)

        self.add_to_history("user", cognitive_context)
        self.add_to_history("assistant", response)

        return response

    def reset(self):
        self.tick_counter = 0
        self.clear_history()