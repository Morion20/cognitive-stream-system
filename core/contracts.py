"""The five contracts of the cognitive kernel.

Design principles (LLM physics, not brain mechanics):
1. Code triggers cognition, the LLM fills it with content. Any thinking the
   model "should" do on its own — it won't (proven empirically: 6 appraisals
   in 660 ticks when self-chosen vs 40 in 49 ticks when scheduled).
2. Copy brain FUNCTIONS, not brain MECHANISMS. Sleep does not have to block;
   forgetting is a controlled decay parameter, not interference; parallel
   minds over one workspace are legal.
3. The Workspace (tick prompt) is the global workspace: the single bottleneck
   every module competes for. Modules never talk to each other directly —
   they publish into the workspace.
4. Every judgement level needs a deterministic anchor in the world (exit
   codes, file existence, numbers) — a model grading a model drifts.

These are contracts, not frameworks: implementations may live anywhere
(including legacy backend/) as long as they honor the signatures.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional


class Drives(ABC):
    """Homeostatic layer (limbic system): turns raw session state into need
    pressures that bias — but never script — behavior."""

    @abstractmethod
    def compute(self, signals: Dict[str, Any]) -> Dict[str, float]:
        """Map observable signals (repetition, stall, contact gap...) to
        need pressures in [0, 1]."""

    @abstractmethod
    def dominant(self, needs: Dict[str, float]) -> str:
        """Name the need that should currently shape mode selection."""


class Workspace(ABC):
    """Global workspace (Baars): assembles the ONE window the cortex sees.
    Owns the token budget; decides what earns a slot this tick."""

    @abstractmethod
    def assemble(self, tick: int, blocks: Dict[str, str]) -> str:
        """Compose the tick context from named blocks. Order and truncation
        policy live here, nowhere else."""


class MemoryLayer(ABC):
    """One layer of the memory stack. Concrete layers: scratch (working),
    episodic (events), semantic (facts), procedural (skills)."""

    @abstractmethod
    def save(self, item: Dict[str, Any]) -> None: ...

    @abstractmethod
    def recall(self, query: str, top_k: int = 5) -> str:
        """Return a formatted block ready for the Workspace."""

    @abstractmethod
    def consolidate(self, evidence: Dict[str, Any]) -> int:
        """Sleep-time maintenance (merge, decay, promote). Returns number of
        items touched. MUST be safe to run in the background — consolidation
        never blocks the awake loop by contract."""


class Metacognition(ABC):
    """Scheduled thinking levels (L1 reflex ... L4 identity). The schedule is
    deterministic code; only the content of a level is generated."""

    @abstractmethod
    def due_level(self, tick: int, state: Dict[str, Any]) -> Optional[str]:
        """Which level (if any) must fire this tick. Never asks the model."""

    @abstractmethod
    async def run(self, level: str, evidence: Dict[str, Any]) -> Dict[str, Any]:
        """Execute the level on aggregated evidence. Returns at least
        {'directive': str} — the binding constraint for lower levels."""


class World(ABC):
    """Effector/sensor boundary. The ONLY source of deterministic truth
    (exit codes, file sizes, API responses) that anchors appraisal."""

    @abstractmethod
    async def act(self, target: str, command: str, timeout: float = 60.0) -> Dict[str, Any]:
        """Execute one action. Result MUST include machine-checkable evidence
        ('status', 'exit_code' or equivalent), not only prose."""

    @abstractmethod
    async def snapshot(self) -> str:
        """Cheap read-only observation of the environment."""
