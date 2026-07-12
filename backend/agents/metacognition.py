"""Metacognition agents: L1 appraisal reflex and L3 strategic reviewer.

Both are deliberately stateless — every call is a fresh, single-shot request.
The scheduling lives in the orchestrator (code decides WHEN to think);
these agents only produce the content of the thought.
"""

from backend.agents.base_agent import BaseAgent
from backend.config import PROMPTS_DIR


class AppraisalAgent(BaseAgent):
    """L1 reflex: judges one executed action against the current commitment."""

    def __init__(self):
        prompt_path = PROMPTS_DIR / "appraisal_en.txt"
        with open(prompt_path, "r", encoding="utf-8") as prompt_file:
            system_prompt = prompt_file.read()
        super().__init__(system_prompt, "Оцінка")

    async def process_input(self, appraisal_context: str) -> str:
        # Stateless: no history, small output budget — this is a reflex.
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": appraisal_context},
        ]
        # 500, not 300: reasoning-tier models (gpt-5.6) spend part of the
        # completion budget on hidden reasoning_tokens before visible output —
        # verified live 11.07 at 206/300 (~69%) on a realistic appraisal, too
        # thin a margin for a harder real tick to risk truncation on.
        return await self.call_deepseek_api(messages, max_tokens=500)


class StrategicReviewerAgent(BaseAgent):
    """L3 review: sees aggregates, decides continue/adjust/pivot, issues a directive."""

    def __init__(self):
        prompt_path = PROMPTS_DIR / "strategic_review_en.txt"
        with open(prompt_path, "r", encoding="utf-8") as prompt_file:
            system_prompt = prompt_file.read()
        super().__init__(system_prompt, "Стратег")

    async def process_input(self, review_context: str) -> str:
        # Stateless: each review judges the current window on its own evidence.
        messages = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": review_context},
        ]
        return await self.call_deepseek_api(messages, max_tokens=1200)
