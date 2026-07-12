"""
ScratchMemory — short-term memory via JSON file.

Role:
  During awake phase: EVERY thought, WSL result, and outward message gets scribbled.
  Quick text search gives the agent fast access to recent experience.
  During sleep: the full scratch dump is fed to the sleep reflector for curation.
  After sleep consolidation: the scratch is cleared — fresh start.

Zero dependencies. Survives restarts. Simple keyword matching.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Optional

from backend.config import BASE_DIR

SCRATCH_FILE = BASE_DIR / "scratch_memory.json"


class ScratchMemory:
    """Short-term scratchpad. Write everything, recall fast, clear on sleep."""

    def __init__(self, file_path: Optional[Path] = None):
        self.path = Path(file_path or SCRATCH_FILE)
        self.available = True  # Always available — no native deps
        self._records: List[Dict] = []
        self._load()

    # ── Write ──────────────────────────────────────────────────────────────

    def scribble(self, tick: int, thought: str = "", thought_type: str = "",
                 action: str = "", outward: str = "", wsl_result: str = ""):
        """Record a cognitive tick into the scratchpad."""
        parts = []
        if thought_type:
            parts.append(f"[{thought_type}]")
        if thought:
            parts.append(thought[:300])
        if action:
            parts.append(f"action={action}")
        if wsl_result:
            parts.append(f"wsl: {wsl_result[:200]}")
        if outward:
            parts.append(f"outward: {outward[:200]}")

        content = " | ".join(parts)
        if not content.strip():
            return

        self._records.append({
            "tick": tick,
            "content": content,
        })
        # Keep bounded — last 200 records max
        if len(self._records) > 200:
            self._records = self._records[-200:]
        self._save()

    # ── Recall (awake) ─────────────────────────────────────────────────────

    def recall_recent(self, query: str = "", top_k: int = 5) -> str:
        """Keyword search of recent scribbles. Used during awake ticks."""
        if not self._records:
            return "- scratch empty"

        if not query:
            # Return last N
            items = [r["content"][:200] for r in self._records[-top_k:]]
            return "\n".join(f"- tick={r['tick']} {r['content'][:180]}" for r in self._records[-top_k:])

        # Simple keyword match
        query_lower = query.lower()
        scored = []
        for r in self._records:
            content_lower = r["content"].lower()
            # Count keyword overlaps
            score = 0
            for word in re.findall(r"\w+", query_lower):
                if word in content_lower:
                    score += 1
            if score > 0:
                scored.append((score, r))

        scored.sort(key=lambda x: x[0], reverse=True)
        top = scored[:top_k]
        if not top:
            return "- no matches"

        return "\n".join(f"- [{s}] tick={r['tick']} {r['content'][:180]}" for s, r in top)

    # ── Dump (sleep) ───────────────────────────────────────────────────────

    def dump_all(self, limit: int = 100) -> List[str]:
        """Return ALL recent scribbles for sleep consolidation."""
        return [r["content"][:300] for r in self._records[-limit:]]

    # ── Clear ──────────────────────────────────────────────────────────────

    def clear(self):
        """Wipe the scratchpad after sleep consolidation."""
        self._records.clear()
        self._save()

    # ── Stats ──────────────────────────────────────────────────────────────

    def count(self) -> int:
        return len(self._records)

    # ── Persistence ────────────────────────────────────────────────────────

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self._records, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def _load(self):
        try:
            if self.path.exists():
                self._records = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            self._records = []
