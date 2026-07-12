"""
SleepReflector — consolidates scratch memory into MemPalace entries.

Called by the orchestrator at the end of each sleep cycle.
Uses a separate LLM call (no function calling) that returns JSON.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import List, Dict

import httpx

from config import (
    DEEPSEEK_API_KEY,
    DEEPSEEK_API_URL,
    DEEPSEEK_MODEL,
    PROMPTS_DIR,
)

log = logging.getLogger(__name__)


class SleepReflector:

    async def consolidate(
        self,
        agent_id: str,
        scratch_dump: str,
        palace_sample: str,
    ) -> List[Dict]:
        """
        Returns a list of dicts: [{key, content, tags, score}, ...].
        Empty list if nothing worth saving.
        """
        template = (PROMPTS_DIR / "sleep.txt").read_text(encoding="utf-8")
        prompt = template.format(
            agent_id=agent_id,
            scratch_dump=scratch_dump[:6000],
            palace_sample=palace_sample[:2000],
        )

        payload = {
            "model": DEEPSEEK_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.3,
            "max_tokens": 2000,
            "response_format": {"type": "json_object"},
        }

        try:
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

            raw = data["choices"][0]["message"]["content"]
            parsed = json.loads(raw)

            # The model may return {"entries": [...]} or just [...]
            if isinstance(parsed, list):
                entries = parsed
            elif isinstance(parsed, dict):
                entries = parsed.get("entries", parsed.get("memories", []))
                if not isinstance(entries, list):
                    entries = []
            else:
                entries = []

            # Validate structure
            valid = []
            for e in entries:
                if isinstance(e, dict) and "key" in e and "content" in e:
                    valid.append({
                        "key": str(e["key"])[:100],
                        "content": str(e["content"])[:1000],
                        "tags": e.get("tags", []),
                        "score": float(e.get("score", 1.0)),
                    })
            return valid

        except Exception as exc:
            log.warning(f"[sleep] Consolidation failed for {agent_id}: {exc}")
            return []
