"""Associative memory graph with reconsolidation (hippocampus analogue).

Function copied from the brain, mechanism translated to LLM physics:

- RECALL is spreading activation: a query activates matching nodes, activation
  flows along edges — so linked memories surface even when they don't match
  the query keywords. This is what "потрібне саме підтягується" means.
- RECONSOLIDATION is belief arithmetic: the LLM (sleep phase) *declares*
  semantic confirmations/contradictions; this code *accounts* for them.
  A belief contradicted by evidence becomes DISPUTED, then SUPERSEDED —
  and every later recall shows the dispute marker. Legends die in daylight.
- FORGETTING is a controlled parameter (decay), not interference. Unused
  beliefs go stale and say so when recalled.

Division of labor (core principle #4): the model judges MEANING, the code
keeps the BOOKS. The model never edits strength/confidence directly.

Pure stdlib, no backend imports, JSON persistence (core rules #1, #2).
Community detection / god-node analytics (Graphify-style, networkx+Leiden)
is a v2 extension behind an optional import — recall does not need it.
"""
from __future__ import annotations

import json
import math
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

NODE_KINDS = ("fact", "belief", "episode", "decision", "principle")
STATUSES = ("active", "disputed", "superseded")
RELATIONS = ("about", "supports", "contradicts", "follows", "born_in")

# Recency half-life for recall ranking (seconds). Old-but-strong memories
# still surface, just ranked below fresh ones.
RECENCY_HALF_LIFE = 7 * 24 * 3600
# A belief not reinforced for this long is flagged stale on recall.
STALE_AFTER = 14 * 24 * 3600
# Confidence below this (or 2+ contradictions) supersedes the node.
SUPERSEDE_CONFIDENCE = 0.35


def _tokens(text: str) -> set:
    return {t for t in re.findall(r"\w+", text.lower()) if len(t) > 2}


@dataclass
class MemoryNode:
    id: str
    content: str
    kind: str = "fact"
    tags: List[str] = field(default_factory=list)
    strength: float = 1.0          # reinforcement bookkeeping (usage)
    confidence: float = 0.8        # truth bookkeeping (evidence)
    status: str = "active"         # active | disputed | superseded
    evidence_for: int = 0
    evidence_against: int = 0
    born_tick: int = 0
    created_ts: float = field(default_factory=time.time)
    last_used_ts: float = field(default_factory=time.time)


@dataclass
class MemoryEdge:
    src: str
    dst: str
    relation: str = "about"
    weight: float = 1.0


class MemoryGraph:
    """Associative long-term memory. One instance per palace."""

    MAX_NODES = 2000

    def __init__(self, file_path: Path | str):
        self.path = Path(file_path)
        self.nodes: Dict[str, MemoryNode] = {}
        self.edges: List[MemoryEdge] = []
        self._adj: Dict[str, List[int]] = {}   # node_id -> edge indexes
        self._load()

    # ── Write ────────────────────────────────────────────────────────────────

    def add(self, content: str, kind: str = "fact", tags: Optional[List[str]] = None,
            born_tick: int = 0, confidence: float = 0.8) -> str:
        """Add a node; near-duplicates reinforce the existing node instead."""
        content = " ".join(content.split())[:400]
        if not content:
            return ""
        if kind not in NODE_KINDS:
            kind = "fact"

        existing = self.find_similar(content, threshold=0.65)
        if existing:
            self.reinforce(existing.id)
            existing.tags = sorted(set(existing.tags) | set(tags or []))
            return existing.id

        node_id = self._make_id(content)
        self.nodes[node_id] = MemoryNode(
            id=node_id, content=content, kind=kind,
            tags=[t.strip().lower() for t in (tags or []) if t.strip()],
            born_tick=born_tick, confidence=max(0.05, min(1.0, confidence)),
        )
        self._prune()
        self._save()
        return node_id

    def link(self, src_id: str, dst_id: str, relation: str = "about", weight: float = 1.0):
        if src_id not in self.nodes or dst_id not in self.nodes or src_id == dst_id:
            return
        if relation not in RELATIONS:
            relation = "about"
        for idx in self._adj.get(src_id, []):
            edge = self.edges[idx]
            if edge.dst == dst_id and edge.relation == relation:
                edge.weight = min(3.0, edge.weight + 0.25)   # repeated link = stronger
                self._save()
                return
        edge = MemoryEdge(src=src_id, dst=dst_id, relation=relation,
                          weight=max(0.1, min(3.0, weight)))
        self.edges.append(edge)
        idx = len(self.edges) - 1
        self._adj.setdefault(src_id, []).append(idx)
        self._adj.setdefault(dst_id, []).append(idx)
        self._save()

    def reinforce(self, node_id: str):
        node = self.nodes.get(node_id)
        if node:
            node.strength = min(5.0, node.strength + 0.2)
            node.last_used_ts = time.time()
            self._save()

    def decay_all(self, factor: float = 0.985):
        """Sleep-time maintenance. Controlled forgetting, never deletion of
        disputed history — superseded nodes stay as tombstones with markers."""
        now = time.time()
        for node in self.nodes.values():
            node.strength = max(0.1, node.strength * factor)
            if node.kind == "belief" and now - node.last_used_ts > STALE_AFTER:
                node.confidence = max(0.1, node.confidence * 0.97)
        self._save()

    # ── Reconsolidation ──────────────────────────────────────────────────────

    def apply_belief_update(self, claim: str, status: str, evidence: str,
                            tick: int = 0) -> str:
        """LLM declared a claim confirmed/contradicted; do the accounting.

        Returns a short log line describing what happened.
        """
        status = status.strip().lower()
        target = self.find_similar(claim, threshold=0.35)
        if target is None:
            # New claim entering the belief system
            node_id = self.add(claim, kind="belief", born_tick=tick,
                               confidence=0.75 if status == "confirmed" else 0.4)
            target = self.nodes.get(node_id)
            if target is None:
                return "belief_update: empty claim ignored"

        if status == "confirmed":
            target.evidence_for += 1
            target.confidence = min(1.0, target.confidence + 0.15)
            if target.status == "disputed" and target.confidence > 0.6:
                target.status = "active"
            self.reinforce(target.id)
            outcome = f"confirmed → confidence {target.confidence:.2f}"
        elif status == "contradicted":
            target.evidence_against += 1
            target.confidence = max(0.05, target.confidence - 0.3)
            target.status = "disputed"
            if evidence.strip():
                ev_id = self.add(evidence, kind="fact", born_tick=tick, confidence=0.9)
                if ev_id:
                    self.link(ev_id, target.id, "contradicts", weight=1.5)
            if (target.confidence < SUPERSEDE_CONFIDENCE
                    or target.evidence_against >= 2):
                target.status = "superseded"
            outcome = f"contradicted → {target.status}, confidence {target.confidence:.2f}"
        else:
            return f"belief_update: unknown status '{status}' ignored"

        self._save()
        return f"belief_update [{target.id}]: {outcome}"

    # ── Recall (spreading activation) ────────────────────────────────────────

    def recall(self, query: str, top_k: int = 5, hops: int = 2) -> List[Tuple[float, MemoryNode]]:
        if not self.nodes:
            return []
        query_tokens = _tokens(query)
        now = time.time()

        # Seed activation: keyword relevance × strength × recency
        activation: Dict[str, float] = {}
        for node in self.nodes.values():
            node_tokens = _tokens(node.content + " " + " ".join(node.tags))
            hits = len(query_tokens & node_tokens)
            if hits:
                recency = 0.4 + 0.6 * math.exp(-(now - node.last_used_ts) / RECENCY_HALF_LIFE)
                activation[node.id] = hits * node.strength * recency

        # Spread along edges: linked memories surface without keyword match
        frontier = dict(activation)
        for _ in range(hops):
            spread: Dict[str, float] = {}
            for node_id, act in frontier.items():
                for idx in self._adj.get(node_id, []):
                    edge = self.edges[idx]
                    other = edge.dst if edge.src == node_id else edge.src
                    gain = act * edge.weight * 0.5
                    if gain > 0.05:
                        spread[other] = max(spread.get(other, 0.0), gain)
            for node_id, act in spread.items():
                if act > activation.get(node_id, 0.0):
                    activation[node_id] = act
            frontier = spread
            if not frontier:
                break

        ranked = sorted(activation.items(), key=lambda kv: kv[1], reverse=True)
        result = []
        for node_id, act in ranked[:top_k]:
            node = self.nodes[node_id]
            node.last_used_ts = now   # recall = use
            result.append((act, node))
        if result:
            self._save()
        return result

    def format_block(self, query: str, top_k: int = 5) -> str:
        """Workspace-ready block. Disputed/superseded/stale memories carry
        explicit markers — a legend can no longer pose as a fact."""
        hits = self.recall(query, top_k=top_k)
        if not hits:
            return "- graph memory empty or no associations"
        now = time.time()
        lines = []
        for _, node in hits:
            marker = ""
            if node.status != "active":
                contradictor = self._first_contradictor(node.id)
                because = f" — see: {contradictor.content[:90]}" if contradictor else ""
                marker = f" ⚠ {node.status.upper()}{because}"
            elif node.kind == "belief" and now - node.created_ts > STALE_AFTER \
                    and node.evidence_for == 0:
                marker = " (stale belief — verify before trusting)"
            lines.append(f"- [{node.kind}] {node.content[:200]}{marker}")
        return "\n".join(lines)

    # ── Analytics ────────────────────────────────────────────────────────────

    def god_nodes(self, top_k: int = 5) -> List[MemoryNode]:
        """Most-connected memories — identity-core candidates (v2 uses these)."""
        degree: Dict[str, float] = {}
        for edge in self.edges:
            degree[edge.src] = degree.get(edge.src, 0.0) + edge.weight
            degree[edge.dst] = degree.get(edge.dst, 0.0) + edge.weight
        ranked = sorted(degree.items(), key=lambda kv: kv[1], reverse=True)
        return [self.nodes[nid] for nid, _ in ranked[:top_k] if nid in self.nodes]

    def stats(self) -> Dict[str, int]:
        by_status = {"active": 0, "disputed": 0, "superseded": 0}
        for node in self.nodes.values():
            by_status[node.status] = by_status.get(node.status, 0) + 1
        return {"nodes": len(self.nodes), "edges": len(self.edges), **by_status}

    # ── Internals ────────────────────────────────────────────────────────────

    def find_similar(self, content: str, threshold: float = 0.65) -> Optional[MemoryNode]:
        """Token-Jaccard nearest node (v1; embeddings can replace this later)."""
        probe = _tokens(content)
        if not probe:
            return None
        best, best_score = None, 0.0
        for node in self.nodes.values():
            node_tokens = _tokens(node.content)
            union = probe | node_tokens
            if not union:
                continue
            score = len(probe & node_tokens) / len(union)
            if score > best_score:
                best, best_score = node, score
        return best if best_score >= threshold else None

    def _first_contradictor(self, node_id: str) -> Optional[MemoryNode]:
        for idx in self._adj.get(node_id, []):
            edge = self.edges[idx]
            if edge.relation == "contradicts" and edge.dst == node_id:
                return self.nodes.get(edge.src)
        return None

    def _make_id(self, content: str) -> str:
        base = re.sub(r"[^\w]+", "_", content.lower()).strip("_")[:48] or "node"
        node_id, n = base, 2
        while node_id in self.nodes:
            node_id = f"{base}_{n}"
            n += 1
        return node_id

    def _prune(self):
        if len(self.nodes) <= self.MAX_NODES:
            return
        removable = sorted(
            (n for n in self.nodes.values() if not self._adj.get(n.id)),
            key=lambda n: (n.strength, n.last_used_ts),
        )
        for node in removable[: len(self.nodes) - self.MAX_NODES]:
            del self.nodes[node.id]

    def _rebuild_adjacency(self):
        self._adj = {}
        for idx, edge in enumerate(self.edges):
            self._adj.setdefault(edge.src, []).append(idx)
            self._adj.setdefault(edge.dst, []).append(idx)

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "nodes": [asdict(n) for n in self.nodes.values()],
                "edges": [asdict(e) for e in self.edges],
            }
            self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=1),
                                 encoding="utf-8")
        except Exception:
            pass

    def _load(self):
        try:
            if not self.path.exists():
                return
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            node_fields = set(MemoryNode.__dataclass_fields__)
            edge_fields = set(MemoryEdge.__dataclass_fields__)
            for item in payload.get("nodes", []):
                if isinstance(item, dict) and item.get("id") and item.get("content"):
                    node = MemoryNode(**{k: v for k, v in item.items() if k in node_fields})
                    self.nodes[node.id] = node
            for item in payload.get("edges", []):
                if isinstance(item, dict) and item.get("src") in self.nodes \
                        and item.get("dst") in self.nodes:
                    self.edges.append(MemoryEdge(
                        **{k: v for k, v in item.items() if k in edge_fields}))
            self._rebuild_adjacency()
        except Exception:
            self.nodes, self.edges, self._adj = {}, [], {}
