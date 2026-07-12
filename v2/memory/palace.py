"""
Shared long-term MemPalace.

All agents can read. Agents write curated knowledge during sleep.
Uses simple keyword scoring — no embedding dependency.
"""
from __future__ import annotations

from typing import Dict, List

from memory.db import get_conn
from config import PALACE_RECALL_TOP_K


class MemPalace:

    def save(
        self,
        agent_id: str,
        key: str,
        content: str,
        tags: List[str] | None = None,
        score: float = 1.0,
    ):
        """Save or update a knowledge entry."""
        tags_str = ",".join(tags or [])
        conn = get_conn()
        existing = conn.execute(
            "SELECT id FROM palace WHERE agent_id = ? AND key = ?",
            (agent_id, key),
        ).fetchone()
        if existing:
            conn.execute(
                "UPDATE palace SET content=?, tags=?, score=?, ts=unixepoch() WHERE id=?",
                (content[:1000], tags_str, score, existing["id"]),
            )
        else:
            conn.execute(
                "INSERT INTO palace(agent_id, key, content, tags, score) VALUES (?,?,?,?,?)",
                (agent_id, key, content[:1000], tags_str, score),
            )
        conn.commit()

    def search(self, query: str, top_k: int = PALACE_RECALL_TOP_K) -> str:
        """Keyword search across all agents' entries. Returns formatted text block."""
        conn = get_conn()
        rows = conn.execute(
            "SELECT agent_id, key, content, score FROM palace ORDER BY score DESC, ts DESC LIMIT 200"
        ).fetchall()
        if not rows:
            return "- palace empty"

        if not query.strip():
            top = rows[:top_k]
        else:
            q_words = query.lower().split()
            scored: List[tuple] = []
            for r in rows:
                text = (r["key"] + " " + r["content"] + " " + r["tags"]).lower()
                hits = sum(1 for w in q_words if w in text)
                if hits:
                    scored.append((hits * r["score"], r))
            scored.sort(key=lambda x: x[0], reverse=True)
            top = [r for _, r in scored[:top_k]] or [dict(r) for r in rows[:top_k]]

        return "\n".join(
            f"[{r['agent_id']}] {r['key']}: {r['content'][:200]}" for r in top
        )

    def get_all(self, limit: int = 100) -> List[Dict]:
        conn = get_conn()
        rows = conn.execute(
            "SELECT agent_id, key, content, tags, score, ts "
            "FROM palace ORDER BY score DESC, ts DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
