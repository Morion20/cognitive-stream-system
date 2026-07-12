"""
MemPalace-backed persistent memory for the cognitive agent.

Replaces AuraMemoryService with the same interface, backed by MemPalace's
4-layer memory stack (L0 Identity → L1 Essential → L2 On-Demand → L3 Deep Search).

Storage uses MemPalace's `add_drawer` for sleep consolidation.
Search uses L3 semantic search via ChromaDB.
"""

from __future__ import annotations

import os
import uuid
from pathlib import Path
from typing import Dict, List, Optional

from mempalace.layers import MemoryStack, Layer3
from mempalace.palace import get_collection
from mempalace.miner import add_drawer

from backend.config import BASE_DIR


# ── Palace path ────────────────────────────────────────────────────────────
MEMPALACE_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mempalace_palace")


class MemPalaceMemoryService:
    """Persistent memory via MemPalace's 4-layer stack.

    API-compatible with AuraMemoryService so the orchestrator needs no changes.
    """

    WING = "cognitive-agent"

    def __init__(self, palace_path: Optional[str] = None):
        self.palace_path = palace_path or MEMPALACE_PATH
        self.available = True  # MemPalace is always available once installed
        self.last_recall_summary = ""
        self.last_sleep_summary = ""
        self.last_stats: Dict[str, object] = {
            "available": True,
            "total_records": 0,
            "last_stored": 0,
            "last_archived": 0,
        }

        # Ensure palace exists
        Path(self.palace_path).mkdir(parents=True, exist_ok=True)
        self.stack = MemoryStack(palace_path=self.palace_path)
        self._refresh_stats()

    # ── Awake-phase recall ─────────────────────────────────────────────────

    def recall_for_tick(
        self,
        task: str,
        active_nodes: List[str],
        unresolved_items: List[str],
        self_state: Dict[str, object],
        pending_external_inputs: List[str],
        top_k: int = 5,
    ) -> Dict[str, object]:
        """Semantic search for relevant memories during awake ticks."""
        # Build query from the agent's current mental state
        query_parts = [task.strip()]
        dominant_need = str(self_state.get("dominant_need", "orientation"))
        commitment = str(self_state.get("commitment", "")).strip()
        if dominant_need:
            query_parts.append(dominant_need)
        if commitment:
            query_parts.append(commitment)
        if pending_external_inputs:
            query_parts.append(pending_external_inputs[0])
        if active_nodes:
            query_parts.extend(active_nodes[:2])
        if unresolved_items:
            query_parts.extend(unresolved_items[:2])

        query = " | ".join(part for part in query_parts if part)[:500]

        # L3 deep search
        try:
            l3 = Layer3(self.palace_path)
            raw_hits = l3.search_raw(query, n_results=top_k)
        except Exception:
            raw_hits = []

        items = [self._format_hit(hit) for hit in raw_hits]
        text = "\n".join(f"- {item}" for item in items) or "- no persistent recall"
        self.last_recall_summary = text
        self._refresh_stats()
        return {"query": query, "items": items, "text": text}

    # ── Sleep-phase recall ─────────────────────────────────────────────────

    def recall_for_sleep(
        self,
        task: str,
        recent_events: List[str],
        self_state: Dict[str, object],
        needs_state: Dict[str, float],
        top_k: int = 8,
    ) -> Dict[str, object]:
        """Broader recall during sleep consolidation."""
        dominant_need = str(self_state.get("dominant_need", "orientation"))
        strongest_needs = sorted(needs_state.items(), key=lambda item: item[1], reverse=True)[:3]
        query_parts = [task.strip(), f"sleep reflection {dominant_need}"]
        query_parts.extend(f"{name} {value:.2f}" for name, value in strongest_needs)
        query_parts.extend(recent_events[:4])
        query = " | ".join(part for part in query_parts if part)[:700]

        try:
            l3 = Layer3(self.palace_path)
            raw_hits = l3.search_raw(query, n_results=top_k)
        except Exception:
            raw_hits = []

        items = [self._format_hit(hit) for hit in raw_hits]
        text = "\n".join(f"- {item}" for item in items) or "- no persistent recall"
        return {"query": query, "items": items, "text": text}

    # ── Sleep consolidation (write) ────────────────────────────────────────

    def apply_sleep_reflection(
        self,
        iteration: int,
        reflection: Dict[str, object],
        task: str,
        needs_state: Dict[str, float],
        self_state: Dict[str, object],
    ) -> Dict[str, object]:
        """Store consolidated memories from the sleep cycle into MemPalace."""
        stored = 0
        stored_by_level = {"identity": 0, "domain": 0, "decisions": 0, "working": 0}
        dominant_need = str(self_state.get("dominant_need", "orientation"))

        # Map reflection sections to MemPalace rooms
        store_plan = [
            ("store_identity", "identity"),
            ("store_domain", "domain"),
            ("store_decisions", "decisions"),
            ("store_working", "working"),
        ]

        col = None
        try:
            col = get_collection(self.palace_path, create=True)
        except Exception:
            pass

        if col is None:
            return {
                "stored": 0, "archived": 0, "total_records": 0,
                "summary": "MemPalace collection unavailable during sleep consolidation.",
            }

        for key, room in store_plan:
            for item_text in reflection.get(key, [])[:8]:
                if not str(item_text).strip():
                    continue
                try:
                    add_drawer(
                        collection=col,
                        wing=self.WING,
                        room=room,
                        content=str(item_text).strip(),
                        source_file=f"tick_{iteration}",
                        chunk_index=stored,
                        agent="cognitive-stream",
                    )
                    stored += 1
                    stored_by_level[room] += 1
                except Exception:
                    pass

        # Store cycle summary and dominant patterns
        cycle_summary = str(reflection.get("cycle_summary", "")).strip()
        if cycle_summary:
            try:
                add_drawer(col, self.WING, "domain", cycle_summary, f"tick_{iteration}_summary", stored, "cognitive-stream")
                stored += 1
                stored_by_level["domain"] += 1
            except Exception:
                pass

        for pattern in reflection.get("dominant_patterns", [])[:5]:
            if str(pattern).strip():
                try:
                    add_drawer(col, self.WING, "domain", f"Pattern: {pattern}", f"tick_{iteration}_pattern", stored, "cognitive-stream")
                    stored += 1
                    stored_by_level["domain"] += 1
                except Exception:
                    pass

        # Store ritual outputs if present
        ritual = reflection.get("ritual") if isinstance(reflection, dict) else None
        if ritual:
            confession = str(ritual.get("confession", "")).strip()
            if confession:
                try:
                    add_drawer(col, self.WING, "decisions", f"Confession: {confession}", f"tick_{iteration}_ritual", stored, "cognitive-stream")
                    stored += 1
                    stored_by_level["decisions"] += 1
                except Exception:
                    pass

        self._refresh_stats(last_stored=stored)

        need_snapshot = ", ".join(f"{key}={float(value):.2f}" for key, value in needs_state.items())
        self.last_sleep_summary = (
            f"MemPalace sleep consolidation: stored={stored}, records={self.last_stats['total_records']}, "
            f"identity={stored_by_level['identity']}, domain={stored_by_level['domain']}, "
            f"decisions={stored_by_level['decisions']}, working={stored_by_level['working']}, "
            f"dominant_need={dominant_need}, needs=[{need_snapshot}]"
        )

        return {
            "stored": stored,
            "archived": 0,
            "total_records": self.last_stats["total_records"],
            "summary": self.last_sleep_summary,
            "stored_by_level": stored_by_level,
        }

    # ── Stats ──────────────────────────────────────────────────────────────

    def get_stats(self) -> Dict[str, object]:
        return dict(self.last_stats)

    def get_identity(self) -> str:
        """Return MemPalace L0+L1 wake-up context (identity + essential story)."""
        try:
            return self.stack.wake_up()
        except Exception:
            return ""

    def _refresh_stats(self, last_stored: int = 0, last_archived: int = 0):
        total_records = 0
        try:
            col = get_collection(self.palace_path, create=False)
            total_records = col.count()
        except Exception:
            total_records = 0

        self.last_stats = {
            "available": True,
            "total_records": total_records,
            "last_stored": last_stored,
            "last_archived": last_archived,
        }

    # ── Formatting ─────────────────────────────────────────────────────────

    @staticmethod
    def _format_hit(hit: Dict) -> str:
        wing = hit.get("wing", "?")
        room = hit.get("room", "?")
        text = hit.get("text", "")[:200]
        similarity = hit.get("similarity", 0.0)
        return f"[{wing}/{room}] sim={similarity:.2f} {text}"
