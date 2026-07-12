"""PhaseLedger — durable record of externally-verified mission phases.

A phase entry exists ONLY after ground_phase_completion (metacognition.py)
confirms it: real constituent directions with real advanced history in the
AppraisalLedger, backed by real verification evidence from the triggering
tick — never because the model said so in prose.

This is the answer to a question none of our other judges ask: not "is this
one claim honest" (L1), not "is this window of ticks healthy" (L3), but
"is the plan converging — has any named body of work actually, provably,
finished." Without it, an honest system can still run forever producing
well-grounded documents without ever closing anything.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Dict, List


class PhaseLedger:
    """JSON-persisted record of verified-complete phases."""

    def __init__(self, file_path: Path | str):
        self.path = Path(file_path)
        self._phases: Dict[str, Dict] = {}
        self._load()

    # ── Write ────────────────────────────────────────────────────────────────

    def record(self, phase_name: str, tick: int, directions: List[str], evidence_summary: str):
        self._phases[phase_name] = {
            "phase_name": phase_name,
            "verified_at_tick": tick,
            "directions": directions,
            "evidence_summary": evidence_summary[:300],
            "ts": time.time(),
        }
        self._save()

    # ── Read ─────────────────────────────────────────────────────────────────

    def is_verified(self, phase_name: str) -> bool:
        return phase_name in self._phases

    def summary_block(self) -> str:
        if not self._phases:
            return "- no phases verified complete yet"
        ordered = sorted(self._phases.values(), key=lambda p: p["verified_at_tick"])
        return "\n".join(
            f"- {p['phase_name']} (verified tick {p['verified_at_tick']}): "
            f"{', '.join(p['directions'])}"
            for p in ordered
        )

    def count(self) -> int:
        return len(self._phases)

    def to_list(self) -> List[Dict]:
        return list(self._phases.values())

    # ── Persistence ──────────────────────────────────────────────────────────

    def load(self, records: List[Dict]):
        for record in records:
            if isinstance(record, dict) and record.get("phase_name"):
                self._phases[record["phase_name"]] = record

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(list(self._phases.values()), ensure_ascii=False, indent=1),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _load(self):
        try:
            if not self.path.exists():
                return
            items = json.loads(self.path.read_text(encoding="utf-8"))
            for item in items:
                if isinstance(item, dict) and item.get("phase_name"):
                    self._phases[item["phase_name"]] = item
        except Exception:
            self._phases = {}
