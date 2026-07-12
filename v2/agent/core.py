"""
CognitiveAgent — single LLM agent using DeepSeek function calling.

One instance per agent_id. Maintains its own conversation history
for context continuity across ticks. History is trimmed on sleep.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

from config import (
    DEEPSEEK_API_KEY,
    DEEPSEEK_API_URL,
    DEEPSEEK_MODEL,
    MAX_TOKENS,
    PROMPTS_DIR,
)
from env.tools import TOOL_SCHEMAS


@dataclass
class ToolCall:
    id: str
    name: str
    args: Dict[str, Any]


@dataclass
class TickResult:
    thought: str                    # content field (may be empty when tool_calls present)
    tool_calls: List[ToolCall] = field(default_factory=list)


class CognitiveAgent:
    """One cognitive agent. Call tick() each cycle."""

    MAX_HISTORY = 60  # messages kept (older trimmed to save tokens)

    def __init__(self, agent_id: str, temperature: float = 0.75):
        self.agent_id = agent_id
        self.temperature = temperature
        self._history: List[Dict] = []
        self._system_prompt: Optional[str] = None

    def init_prompt(self, mission: str, focus_hint: str = ""):
        """Load and render the system prompt. Call once before first tick."""
        template = (PROMPTS_DIR / "cognitive.txt").read_text(encoding="utf-8")
        self._system_prompt = template.format(
            mission=mission,
            agent_id=self.agent_id,
            focus_hint=focus_hint or "no specific initial focus — explore freely",
        )

    async def tick(self, context: str) -> TickResult:
        """
        One cognitive tick.
        context — a formatted string with tick number, scratch, palace recall, etc.
        Returns a TickResult with optional tool_calls.
        """
        self._history.append({"role": "user", "content": context})
        self._trim_history()

        messages = [{"role": "system", "content": self._system_prompt}] + self._history

        response_msg = await self._call_api(messages)

        # Store assistant turn
        self._history.append(response_msg)

        return self._parse_response(response_msg)

    def record_tool_result(self, tool_call_id: str, result: str):
        """Feed tool execution result back into the conversation."""
        self._history.append({
            "role": "tool",
            "tool_call_id": tool_call_id,
            "content": result[:2000],  # cap very long outputs
        })

    def reset_history(self):
        """Called after sleep — wipe conversation, keep system prompt."""
        self._history.clear()

    # ── Private ─────────────────────────────────────────────────────────────

    def _trim_history(self):
        if len(self._history) > self.MAX_HISTORY:
            # Keep last MAX_HISTORY messages
            self._history = self._history[-self.MAX_HISTORY:]

    async def _call_api(self, messages: List[Dict]) -> Dict:
        payload = {
            "model": DEEPSEEK_MODEL,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": MAX_TOKENS,
            "tools": TOOL_SCHEMAS,
            "tool_choice": "auto",
        }
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                DEEPSEEK_API_URL,
                headers={
                    "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
                    "Content-Type": "application/json",
                },
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
        return data["choices"][0]["message"]

    def _parse_response(self, message: Dict) -> TickResult:
        thought = message.get("content") or ""
        raw_calls = message.get("tool_calls") or []
        tool_calls = [
            ToolCall(
                id=tc["id"],
                name=tc["function"]["name"],
                args=json.loads(tc["function"].get("arguments", "{}")),
            )
            for tc in raw_calls
        ]
        return TickResult(thought=thought, tool_calls=tool_calls)
