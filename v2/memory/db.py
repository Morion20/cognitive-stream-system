"""
SQLite WAL shared database — single file, all agents write to it.

Tables:
  scratch  — per-agent short-term working memory (private, cleared on sleep)
  palace   — shared long-term memory (written on sleep, read by all)
  messages — inter-agent message bus (explicit communication)
"""
import sqlite3
import threading
from pathlib import Path

# Lazy import to avoid circular deps at module level
_local = threading.local()


def _get_db_path():
    from config import DB_PATH
    return DB_PATH


def get_conn() -> sqlite3.Connection:
    """Thread-local connection. Reused across calls in the same thread."""
    if not hasattr(_local, "conn") or _local.conn is None:
        db_path = _get_db_path()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(db_path), check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.row_factory = sqlite3.Row
        _local.conn = conn
    return _local.conn


def init_db():
    """Create all tables. Safe to call multiple times."""
    conn = get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS scratch (
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_id TEXT    NOT NULL,
            tick     INTEGER NOT NULL,
            content  TEXT    NOT NULL,
            ts       INTEGER NOT NULL DEFAULT (unixepoch())
        );
        CREATE INDEX IF NOT EXISTS idx_scratch_agent
            ON scratch(agent_id, id DESC);

        CREATE TABLE IF NOT EXISTS palace (
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_id TEXT    NOT NULL,
            key      TEXT    NOT NULL,
            content  TEXT    NOT NULL,
            tags     TEXT    NOT NULL DEFAULT '',
            score    REAL    NOT NULL DEFAULT 1.0,
            ts       INTEGER NOT NULL DEFAULT (unixepoch())
        );
        CREATE INDEX IF NOT EXISTS idx_palace_score
            ON palace(score DESC, ts DESC);

        CREATE TABLE IF NOT EXISTS messages (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            from_id TEXT    NOT NULL,
            to_id   TEXT    NOT NULL,
            text    TEXT    NOT NULL,
            read    INTEGER NOT NULL DEFAULT 0,
            ts      INTEGER NOT NULL DEFAULT (unixepoch())
        );
        CREATE INDEX IF NOT EXISTS idx_messages_to
            ON messages(to_id, read, ts DESC);
    """)
    conn.commit()
