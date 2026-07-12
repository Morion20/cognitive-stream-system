"""Clean cognitive kernel.

Dependency-free contracts + first clean modules. The legacy backend/ is
strangled into these contracts module by module — see core/README.md
for the migration map.
"""
from core.skills import Skill, SkillLibrary
from core.memory_graph import MemoryGraph, MemoryNode, MemoryEdge

__all__ = ["Skill", "SkillLibrary", "MemoryGraph", "MemoryNode", "MemoryEdge"]
