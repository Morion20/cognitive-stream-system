"""
Per-agent short-term scratch memory.

Private — only the owning agent reads and writes.
Cleared after each sleep consolidation cycle.
"""
from __future__ import annotations

from memory.db import get_conn
from config import MAX_SCRATCH_RECORDS


class ScratchMemory:
    def __init__(self, agent_id: str):
        self.agent_id = agent_id

    def scribble(self, tick: int, content: str):
        """Write a record. Older records beyond MAX_SCRATCH_RECORDS are purged."""
        if not content.strip():
            return
        conn = get_conn()
        conn.execute(
            "INSERT INTO scratch(agent_id, tick, content) VALUES (?, ?, ?)",
            (self.agent_id, tick, content[:500]),
        )
        conn.commit()
        # Keep memory bounded
        conn.execute(
            """DELETE FROM scratch WHERE agent_id = ? AND id NOT IN (
                SELECT id FROM scratch WHERE agent_id = ? ORDER BY id DESC LIMIT ?
            )""",
            (self.agent_id, self.agent_id, MAX_SCRATCH_RECORDS),
        )
        conn.commit()

    def recall_recent(self, top_k: int = 10) -> str:
        """Return recent entries as a readable block."""
        conn = get_conn()
        rows = conn.execute(
            "SELECT tick, content FROM scratch WHERE agent_id = ? ORDER BY id DESC LIMIT ?",
            (self.agent_id, top_k),
        ).fetchall()
        if not rows:
            return "- scratch empty"
        return "\n".join(
            f"[t={r['tick']}] {r['content']}" for r in reversed(rows)
        )

    def dump_all(self) -> str:
        """Full chronological dump for sleep consolidation."""
        conn = get_conn()
        rows = conn.execute(
            "SELECT tick, content FROM scratch WHERE agent_id = ? ORDER BY id ASC",
            (self.agent_id,),
        ).fetchall()
        if not rows:
            return "- empty"
        return "\n".join(f"[t={r['tick']}] {r['content']}" for r in rows)

    def clear(self):
        """Wipe after sleep. Fresh start."""
        conn = get_conn()
        conn.execute("DELETE FROM scratch WHERE agent_id = ?", (self.agent_id,))
        conn.commit()

    def count(self) -> int:
        conn = get_conn()
        row = conn.execute(
            "SELECT COUNT(*) AS n FROM scratch WHERE agent_id = ?",
            (self.agent_id,),
        ).fetchone()
        return row["n"] if row else 0
