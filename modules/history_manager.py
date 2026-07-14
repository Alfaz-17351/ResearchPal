import sqlite3
import json
import uuid
from datetime import datetime
from typing import List, Dict


class HistoryManager:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    name TEXT,
                    created_at TEXT,
                    updated_at TEXT
                )"""
            )
            conn.execute(
                """CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT,
                    role TEXT,
                    content TEXT,
                    sources TEXT,
                    timestamp TEXT,
                    FOREIGN KEY (session_id) REFERENCES sessions(id)
                )"""
            )
            conn.commit()

    def save_session(self, name: str, messages: List[Dict]) -> str:
        session_id = str(uuid.uuid4())[:8]
        now = datetime.now().isoformat()

        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                "INSERT INTO sessions VALUES (?, ?, ?, ?)",
                (session_id, name, now, now),
            )
            for msg in messages:
                conn.execute(
                    "INSERT INTO messages (session_id, role, content, sources, timestamp) VALUES (?, ?, ?, ?, ?)",
                    (
                        session_id,
                        msg["role"],
                        msg["content"],
                        json.dumps(msg.get("sources", [])),
                        now,
                    ),
                )
            conn.commit()

        return session_id

    def load_session(self, session_id: str) -> List[Dict]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT role, content, sources FROM messages WHERE session_id = ? ORDER BY id",
                (session_id,),
            ).fetchall()

        messages = []
        for role, content, sources_json in rows:
            msg: Dict = {"role": role, "content": content}
            if sources_json:
                try:
                    msg["sources"] = json.loads(sources_json)
                except Exception:
                    pass
            messages.append(msg)

        return messages

    def list_sessions(self, limit: int = 25) -> List[Dict]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT id, name, created_at FROM sessions ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()

        return [
            {"id": row[0], "name": row[1], "date": (row[2] or "")[:10]}
            for row in rows
        ]

    def delete_session(self, session_id: str):
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
            conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            conn.commit()

    def count_sessions(self) -> int:
        with sqlite3.connect(self.db_path) as conn:
            return conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
