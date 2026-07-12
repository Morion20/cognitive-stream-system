"""Procedural memory — the skill library (basal ganglia analogue).

A skill is a proven recipe: a repeatable way to achieve a class of outcomes
that once cost many ticks of trial and error. Skills are born during sleep
consolidation (the reflector distills them from the cycle's evidence) and
are injected into the tick workspace when relevant — so the stream applies
a known recipe in one tick instead of rediscovering it in ten.

Reinforcement: recall marks a skill as recently offered; the sleep phase
reinforces skills whose direction ended in advanced verdicts and decays
skills that keep being offered without wins.

Pure stdlib, no backend imports (core rule #1). JSON-file persistence.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional


@dataclass
class Skill:
    name: str                 # short snake_case identifier
    when: str                 # trigger conditions — what situation calls for it
    recipe: str               # the concrete how: commands, steps, gotchas
    tags: List[str] = field(default_factory=list)
    born_tick: int = 0
    uses: int = 0             # times offered into the workspace
    wins: int = 0             # reinforcements
    fails: int = 0            # decays
    score: float = 1.0        # net strength; recall is ranked by relevance × score
    ts: float = field(default_factory=time.time)


class SkillLibrary:
    """JSON-backed skill store with keyword recall and reinforcement."""

    MAX_SKILLS = 100

    # Two skills whose (name + when + recipe) token-Jaccard exceeds this are
    # the same skill wearing different names — sleep keeps re-inventing them.
    MERGE_THRESHOLD = 0.45

    def __init__(self, file_path: Path | str):
        self.path = Path(file_path)
        self._skills: Dict[str, Skill] = {}
        self._load()
        merged = self.consolidate()
        if merged:
            self._save()

    # ── Write ────────────────────────────────────────────────────────────────

    def add(self, name: str, when: str, recipe: str,
            tags: Optional[List[str]] = None, born_tick: int = 0) -> bool:
        """Add or update a skill. Returns True if it was new.

        Dedup is semantic, not just by name: sleep re-invents the same recipe
        under new names (proven in battle: 4 'delegate to OpenCode' variants),
        so a near-duplicate merges into the existing skill instead.
        """
        name = self._slug(name)
        if not name or not recipe.strip():
            return False
        existing = self._skills.get(name) or self._find_similar(name, when, recipe)
        if existing:
            # Update recipe/when — the newest distillation wins, strength kept
            existing.when = when.strip()[:300] or existing.when
            existing.recipe = recipe.strip()[:800] or existing.recipe
            existing.tags = sorted(set(existing.tags) | set(tags or []))
            existing.ts = time.time()
            self._save()
            return False
        self._skills[name] = Skill(
            name=name,
            when=when.strip()[:300],
            recipe=recipe.strip()[:800],
            tags=[t.strip().lower() for t in (tags or []) if t.strip()],
            born_tick=born_tick,
        )
        self._prune()
        self._save()
        return True

    def reinforce(self, name: str, win: bool):
        skill = self._skills.get(self._slug(name))
        if not skill:
            return
        if win:
            skill.wins += 1
            skill.score = min(5.0, skill.score + 0.25)
        else:
            skill.fails += 1
            skill.score = max(0.1, skill.score - 0.15)
        self._save()

    # ── Recall ───────────────────────────────────────────────────────────────

    def recall(self, query: str, top_k: int = 3) -> List[Skill]:
        """Rank skills by keyword relevance × strength."""
        if not self._skills:
            return []
        query_words = set(re.findall(r"[a-z0-9]+", query.replace("_", " ").lower()))
        scored = []
        for skill in self._skills.values():
            text = f"{skill.name} {skill.when} {' '.join(skill.tags)}".replace("_", " ").lower()
            text_words = set(re.findall(r"[a-z0-9]+", text))
            hits = len(query_words & text_words)
            if hits:
                scored.append((hits * skill.score, skill))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        top = [skill for _, skill in scored[:top_k]]
        for skill in top:
            skill.uses += 1
        if top:
            self._save()
        return top

    def format_block(self, query: str, top_k: int = 3) -> str:
        """Workspace-ready block of the most relevant skills."""
        skills = self.recall(query, top_k)
        if not skills:
            return "- no relevant skills yet"
        lines = []
        for skill in skills:
            lines.append(
                f"- {skill.name} (wins={skill.wins}): WHEN {skill.when}\n"
                f"  RECIPE: {skill.recipe}"
            )
        return "\n".join(lines)

    def count(self) -> int:
        return len(self._skills)

    def names(self) -> List[str]:
        return sorted(self._skills)

    def consolidate(self) -> int:
        """Merge semantic duplicates accumulated by sleep. Returns merges done.

        Single-linkage clustering (union-find): if A~B and B~C, then A,B,C are
        one skill even when A~C alone is below threshold. The first pairwise
        version missed exactly this — battle data left 4 'delegate' variants
        because the bridging skill got merged away before linking the others.
        The cluster survivor is the member with most evidence (wins, uses,
        then age); all counters flow into it so no reinforcement is lost.
        """
        names = sorted(self._skills)
        parent: Dict[str, str] = {name: name for name in names}

        def find(x: str) -> str:
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        for i, name_a in enumerate(names):
            for name_b in names[i + 1:]:
                if self._similarity(self._skills[name_a], self._skills[name_b]) >= self.MERGE_THRESHOLD:
                    parent[find(name_a)] = find(name_b)

        clusters: Dict[str, List[str]] = {}
        for name in names:
            clusters.setdefault(find(name), []).append(name)

        merged = 0
        for members in clusters.values():
            if len(members) < 2:
                continue
            skills = [self._skills[m] for m in members]
            survivor = max(skills, key=lambda s: (s.wins, s.uses, -s.ts))
            for skill in skills:
                if skill.name == survivor.name:
                    continue
                survivor.uses += skill.uses
                survivor.wins += skill.wins
                survivor.fails += skill.fails
                survivor.score = max(survivor.score, skill.score)
                survivor.tags = sorted(set(survivor.tags) | set(skill.tags))
                if len(skill.recipe) > len(survivor.recipe):
                    survivor.recipe = skill.recipe
                del self._skills[skill.name]
                merged += 1
        return merged

    # ── Private ──────────────────────────────────────────────────────────────

    def _find_similar(self, name: str, when: str, recipe: str) -> Optional[Skill]:
        probe = Skill(name=name, when=when, recipe=recipe)
        best, best_score = None, 0.0
        for skill in self._skills.values():
            score = self._similarity(probe, skill)
            if score > best_score:
                best, best_score = skill, score
        return best if best_score >= self.MERGE_THRESHOLD else None

    @staticmethod
    def _similarity(a: Skill, b: Skill) -> float:
        """Intent similarity: name + when only, on 4-char token roots.

        Recipes are implementation space — two duplicates of the same skill
        differ there the most (paths, commands), so comparing recipes DILUTED
        the score and let 7 'delegate to OpenCode' variants coexist (battle
        finding, test #3). Roots absorb inflection: script/scripts, delegate/
        delegation. Containment handles different intent lengths.
        """
        def roots(skill: Skill) -> set:
            # split snake_case: \w+ would keep 'delegate_big_scripts' as ONE
            # token (root 'dele'), hiding the name from comparison entirely
            text = f"{skill.name} {skill.when}".replace("_", " ").lower()
            tokens = re.findall(r"[a-z0-9]+", text)
            return {t[:4] for t in tokens if len(t) > 2}

        roots_a, roots_b = roots(a), roots(b)
        if not roots_a or not roots_b:
            return 0.0
        inter = roots_a & roots_b
        jaccard = len(inter) / len(roots_a | roots_b)
        # Containment at full weight: a short intent fully contained in a longer
        # one IS the same skill. Guard against tiny generic intents (<5 roots),
        # where containment saturates on noise words alone.
        if min(len(roots_a), len(roots_b)) >= 5:
            containment = len(inter) / min(len(roots_a), len(roots_b))
        else:
            containment = 0.0
        return max(jaccard, containment)

    @staticmethod
    def _slug(name: str) -> str:
        slug = re.sub(r"[^\w]+", "_", name.strip().lower()).strip("_")
        return slug[:60]

    def _prune(self):
        if len(self._skills) <= self.MAX_SKILLS:
            return
        # Drop weakest (lowest score, then oldest) beyond the cap
        ranked = sorted(self._skills.values(), key=lambda s: (s.score, s.ts))
        for skill in ranked[: len(self._skills) - self.MAX_SKILLS]:
            del self._skills[skill.name]

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = [asdict(skill) for skill in self._skills.values()]
            self.path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=1),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _load(self):
        try:
            if not self.path.exists():
                return
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            for item in payload:
                if isinstance(item, dict) and item.get("name") and item.get("recipe"):
                    known = {f for f in Skill.__dataclass_fields__}
                    self._skills[item["name"]] = Skill(
                        **{k: v for k, v in item.items() if k in known}
                    )
        except Exception:
            self._skills = {}
