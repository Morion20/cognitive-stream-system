"""Higher-order reference service: provides ideal reference points and simple alignment scoring."""
from typing import Dict

from backend.memory.mempalace_memory import MemPalaceMemoryService


class HigherReferenceService:
    """Minimal HOR service that returns an ideal target for needs and a short reference text.

    This is intentionally simple: it consults Aura when available and otherwise
    falls back to fixed heuristics. It exposes:
      - get_reference(need) -> {"ideal": float, "text": str}
      - score_alignment(current_value, ideal) -> float (0..1)
    """

    DEFAULT_IDEALS = {
        "coherence": 0.85,
        "novelty": 0.60,
        "agency": 0.75,
        "continuity": 0.70,
        "orientation": 0.90,
        "relation": 0.65,
        "integration": 0.80,
    }

    def __init__(self, memory_service: MemPalaceMemoryService = None):
        self.memory = memory_service or MemPalaceMemoryService()

    def get_reference(self, task: str, need: str) -> Dict[str, object]:
        need = (need or "").lower()
        ideal = float(self.DEFAULT_IDEALS.get(need, 0.6))

        # Try to enrich with Aura recall when available
        try:
            recall = self.memory.recall_for_tick(task, [], [], {}, [])
            text = recall.get("text", "- no persistent reference")
            # light heuristic: if reference mentions the need, nudge ideal slightly
            if need and need in text.lower():
                ideal = min(1.0, ideal + 0.05)
        except Exception:
            text = "- aura unavailable or recall failed"

        return {"ideal": round(ideal, 2), "text": text}

    def score_alignment(self, current_value: float, ideal: float) -> float:
        try:
            cur = float(current_value)
        except Exception:
            cur = 0.0
        score = 1.0 - abs(cur - ideal)
        return max(0.0, min(1.0, round(score, 2)))
