"""SQLite persistence: sessions and their full message history, plus the rolling summary and where it ends."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL DEFAULT 'New chat',
    model TEXT NOT NULL,
    system_prompt TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    summarized_upto INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    content TEXT,
    tool_calls TEXT,
    tool_call_id TEXT,
    name TEXT,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(session_id, id);
"""


class Store:
    def __init__(self, path: str):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._db = sqlite3.connect(path, check_same_thread=False)  # Gradio calls from worker threads
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA foreign_keys = ON")
        self._db.executescript(SCHEMA)
        self._lock = threading.Lock()

    def new_session(self, model: str, system_prompt: str) -> str:
        sid = uuid.uuid4().hex[:12]
        now = time.time()
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO sessions (id, model, system_prompt, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (sid, model, system_prompt, now, now),
            )
        return sid

    def add_message(self, session_id: str, message: dict) -> int:
        with self._lock, self._db:
            cur = self._db.execute(
                "INSERT INTO messages (session_id, role, content, tool_calls, tool_call_id, name, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    session_id,
                    message["role"],
                    message.get("content"),
                    json.dumps(message["tool_calls"]) if message.get("tool_calls") else None,
                    message.get("tool_call_id"),
                    message.get("name"),
                    time.time(),
                ),
            )
            self._db.execute("UPDATE sessions SET updated_at = ? WHERE id = ?", (time.time(), session_id))
            return int(cur.lastrowid)

    def set_title(self, session_id: str, title: str) -> None:
        with self._lock, self._db:
            self._db.execute("UPDATE sessions SET title = ? WHERE id = ?", (title[:60], session_id))

    def update_session(self, session_id: str, **fields) -> None:
        allowed = {"model", "system_prompt", "summary", "summarized_upto"}
        sets = {k: v for k, v in fields.items() if k in allowed}
        if not sets:
            return
        with self._lock, self._db:
            self._db.execute(
                f"UPDATE sessions SET {', '.join(f'{k} = ?' for k in sets)} WHERE id = ?",  # keys are whitelisted
                (*sets.values(), session_id),
            )

    def get_session(self, session_id: str) -> dict | None:
        row = self._db.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        return dict(row) if row else None

    def list_sessions(self, limit: int = 20) -> list[dict]:
        rows = self._db.execute(
            "SELECT s.id, s.title, s.model, s.updated_at, COUNT(m.id) AS n FROM sessions s "
            "LEFT JOIN messages m ON m.session_id = s.id GROUP BY s.id ORDER BY s.updated_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]

    def messages(self, session_id: str, after_id: int = 0) -> list[dict]:
        rows = self._db.execute("SELECT * FROM messages WHERE session_id = ? AND id > ? ORDER BY id", (session_id, after_id)).fetchall()
        out = []
        for r in rows:
            m = {"_id": r["id"], "role": r["role"], "content": r["content"]}
            if r["tool_calls"]:
                m["tool_calls"] = json.loads(r["tool_calls"])
            if r["tool_call_id"]:
                m["tool_call_id"] = r["tool_call_id"]
            if r["name"]:
                m["name"] = r["name"]
            out.append(m)
        return out

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def delete_session(self, session_id: str) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
