"""Thin Aura integration used primarily during sleep consolidation."""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Optional

from backend.config import AURA_MEMORY_DIR, AURA_RECALL_TOP_K

try:
    from aura import Aura, Level
except ImportError:  # pragma: no cover - graceful fallback if Aura is unavailable
    Aura = None
    Level = None


class AuraMemoryService:
    """Persistent memory wrapper around AuraSDK.

    The service keeps awake-phase usage lightweight: prompt recall is cheap and
    real consolidation happens during the sleep cycle.
    """

    def __init__(self, brain_path: Optional[Path] = None):
        self.brain_path = Path(brain_path or AURA_MEMORY_DIR)
        self.available = Aura is not None and Level is not None
        self.last_recall_summary = ""
        self.last_sleep_summary = ""
        self.last_stats: Dict[str, object] = {
            "available": self.available,
            "total_records": 0,
            "last_stored": 0,
            "last_archived": 0,
        }

        if not self.available:
            self.brain = None
            return

        self.brain_path.mkdir(parents=True, exist_ok=True)
        self.brain = Aura(str(self.brain_path))
        self._refresh_stats(last_stored=0, last_archived=0)

    def recall_for_tick(
        self,
        task: str,
        active_nodes: List[str],
        unresolved_items: List[str],
        self_state: Dict[str, object],
        pending_external_inputs: List[str],
        top_k: int = AURA_RECALL_TOP_K,
    ) -> Dict[str, object]:
        if not self.available or not self.brain:
            return {"query": "", "items": [], "text": "- Aura unavailable"}

        query_parts = [task.strip()]
        dominant_need = str(self_state.get("dominant_need", "orientation"))
        commitment = str(self_state.get("commitment", "")).strip()
        if dominant_need:
            query_parts.append(f"dominant need {dominant_need}")
        if commitment:
            query_parts.append(commitment)
        if pending_external_inputs:
            query_parts.append(pending_external_inputs[0])
        if active_nodes:
            query_parts.extend(active_nodes[:2])
        if unresolved_items:
            query_parts.extend(unresolved_items[:2])

        query = " | ".join(part for part in query_parts if part)[:500]
        try:
            results = self.brain.recall_structured(query, top_k=top_k)
        except Exception:
            results = []

        items = [self._format_recall_item(item) for item in results]
        text = "\n".join(f"- {item}" for item in items) or "- no persistent recall"
        self.last_recall_summary = text
        self._refresh_stats(last_stored=self.last_stats.get("last_stored", 0), last_archived=self.last_stats.get("last_archived", 0))
        return {"query": query, "items": items, "text": text}

    def recall_for_sleep(
        self,
        task: str,
        recent_events: List[str],
        self_state: Dict[str, object],
        needs_state: Dict[str, float],
        top_k: int = 8,
    ) -> Dict[str, object]:
        if not self.available or not self.brain:
            return {"query": "", "items": [], "text": "- Aura unavailable"}

        dominant_need = str(self_state.get("dominant_need", "orientation"))
        strongest_needs = sorted(needs_state.items(), key=lambda item: item[1], reverse=True)[:3]
        query_parts = [task.strip(), f"sleep reflection {dominant_need}"]
        query_parts.extend(f"{name} {value:.2f}" for name, value in strongest_needs)
        query_parts.extend(recent_events[:4])
        query = " | ".join(part for part in query_parts if part)[:700]

        try:
            results = self.brain.recall_structured(query, top_k=top_k)
        except Exception:
            results = []

        items = [self._format_recall_item(item) for item in results]
        text = "\n".join(f"- {item}" for item in items) or "- no persistent recall"
        return {"query": query, "items": items, "text": text}

    def apply_sleep_reflection(
        self,
        iteration: int,
        reflection: Dict[str, object],
        task: str,
        needs_state: Dict[str, float],
        self_state: Dict[str, object],
    ) -> Dict[str, object]:
        if not self.available or not self.brain:
            return {
                "stored": 0,
                "archived": 0,
                "total_records": 0,
                "summary": "Aura unavailable during sleep consolidation.",
            }

        stored = 0
        seen_contents = set()
        stored_by_level = {
            "identity": 0,
            "domain": 0,
            "decisions": 0,
            "working": 0,
        }

        dominant_need = str(self_state.get("dominant_need", "orientation"))
        current_mode = str(self_state.get("current_mode", "exploration")).strip()
        cycle_summary = str(reflection.get("cycle_summary", "")).strip()
        awakening = str(reflection.get("awakening", "")).strip()
        patterns = list(reflection.get("dominant_patterns", []))
        self_updates = reflection.get("self_model_updates", {}) if isinstance(reflection.get("self_model_updates"), dict) else {}

        if cycle_summary:
            delta = self._store_unique(
                seen_contents,
                f"Sleep summary at tick {iteration}: {cycle_summary}",
                Level.Domain,
                ["sleep-summary", dominant_need, current_mode],
            )
            stored += delta
            stored_by_level["domain"] += delta

        if awakening:
            delta = self._store_unique(
                seen_contents,
                f"Awakening orientation at tick {iteration}: {awakening}",
                Level.Decisions,
                ["awakening", dominant_need],
            )
            stored += delta
            stored_by_level["decisions"] += delta

        for pattern in patterns[:5]:
            delta = self._store_unique(
                seen_contents,
                f"Dominant pattern: {pattern}",
                Level.Domain,
                ["pattern", dominant_need],
            )
            stored += delta
            stored_by_level["domain"] += delta

        store_plan = [
            ("store_identity", Level.Identity, "identity"),
            ("store_domain", Level.Domain, "domain"),
            ("store_decisions", Level.Decisions, "decisions"),
            ("store_working", Level.Working, "working"),
        ]

        for key, level, counter_key in store_plan:
            for item in reflection.get(key, [])[:8]:
                delta = self._store_unique(
                    seen_contents,
                    str(item).strip(),
                    level,
                    [counter_key, dominant_need],
                )
                stored += delta
                stored_by_level[counter_key] += delta

        # Persist ritual outputs if present
        ritual = reflection.get("ritual") if isinstance(reflection, dict) else None
        if ritual:
            confession = str(ritual.get("confession", "")).strip()
            intent_text = str(ritual.get("intent_text", "")).strip()
            intent_meta = ritual.get("intent", {}) if isinstance(ritual.get("intent", {}), dict) else {}

            if confession:
                delta = self._store_unique(
                    seen_contents,
                    f"Ritual confession at tick {iteration}: {confession}",
                    Level.Domain,
                    ["ritual", dominant_need],
                )
                stored += delta
                stored_by_level["domain"] += delta

            if intent_text:
                delta = self._store_unique(
                    seen_contents,
                    f"Ritual intent at tick {iteration}: {intent_text}",
                    Level.Decisions,
                    ["ritual_intent", dominant_need],
                )
                stored += delta
                stored_by_level["decisions"] += delta

            # also store a compact structured record if intent_meta contains meaningful keys
            if intent_meta:
                meta_summary = ", ".join(f"{k}={v}" for k, v in intent_meta.items() if v)
                if meta_summary:
                    delta = self._store_unique(
                        seen_contents,
                        f"Ritual intent meta at tick {iteration}: {meta_summary}",
                        Level.Working,
                        ["ritual_meta", dominant_need],
                    )
                    stored += delta
                    stored_by_level["working"] += delta

        for field_name, field_value in self_updates.items():
            clean_value = str(field_value).strip()
            if not clean_value or clean_value.lower() in {"none", "keep existing"}:
                continue
            delta = self._store_unique(
                seen_contents,
                f"Self-model update {field_name}: {clean_value}",
                Level.Domain,
                ["self-model", field_name, dominant_need],
            )
            stored += delta
            stored_by_level["domain"] += delta

        report = self.brain.run_maintenance()
        archived = int(getattr(report, "records_archived", 0))
        self._refresh_stats(last_stored=stored, last_archived=archived)

        need_snapshot = ", ".join(
            f"{key}={float(value):.2f}" for key, value in needs_state.items()
        )
        self.last_sleep_summary = (
            f"Aura sleep consolidation: stored={stored}, archived={archived}, records={self.last_stats['total_records']}, "
            f"identity={stored_by_level['identity']}, domain={stored_by_level['domain']}, decisions={stored_by_level['decisions']}, working={stored_by_level['working']}, "
            f"dominant_need={dominant_need}, needs=[{need_snapshot}]"
        )

        return {
            "stored": stored,
            "archived": archived,
            "total_records": self.last_stats["total_records"],
            "summary": self.last_sleep_summary,
            "stored_by_level": stored_by_level,
        }

    def get_stats(self) -> Dict[str, object]:
        return dict(self.last_stats)

    def _store_unique(self, seen_contents: set, content: str, level, tags: List[str]) -> int:
        normalized = content.strip()
        if not normalized or normalized.lower() in seen_contents:
            return 0

        seen_contents.add(normalized.lower())
        self.brain.store(normalized, level=level, tags=tags)
        return 1

    def _format_recall_item(self, item: Dict[str, object]) -> str:
        level = str(item.get("level", "UNKNOWN")).lower()
        content = str(item.get("content", "")).strip()
        strength = float(item.get("strength", item.get("score", 0.0)))
        return f"[{level}] strength={strength:.2f} {content}"

    def _refresh_stats(self, last_stored: int, last_archived: int):
        total_records = 0
        if self.available and self.brain:
            try:
                total_records = int(self.brain.count())
            except Exception:
                total_records = 0

        self.last_stats = {
            "available": self.available,
            "total_records": total_records,
            "last_stored": last_stored,
            "last_archived": last_archived,
        }