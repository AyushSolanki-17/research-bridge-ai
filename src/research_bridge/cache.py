"""Saved OpenAlex answers, so repeat visits are fast and use no allowance."""

import asyncio
import json
import sqlite3
import threading
import time
from typing import Any, Protocol

KEEP_SECONDS = 7 * 24 * 60 * 60


class Cache(Protocol):
    """Where answers are saved. `FileCache` is the one we provide."""

    async def get(self, key: str) -> Any | None:
        """Return the saved answer, or None if there is none or it is too old."""

    async def put(self, key: str, data: Any) -> None:
        """Save an answer that can be written as JSON."""


class FileCache:
    """Keeps answers for 7 days in one SQLite file."""

    def __init__(self, path: str) -> None:
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        self.db.execute("PRAGMA journal_mode = WAL")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS answers (key TEXT PRIMARY KEY, data TEXT, saved_at REAL)"
        )

    async def get(self, key: str) -> Any | None:
        """Return the saved answer, or None if there is none or it is too old."""
        return await asyncio.to_thread(self._get, key)

    async def put(self, key: str, data: Any) -> None:
        """Save an answer, replacing an older one."""
        await asyncio.to_thread(self._put, key, data)

    def close(self) -> None:
        """Close the file. Call this once, when the server stops."""
        self.db.close()

    def _get(self, key: str) -> Any | None:
        with self.lock:
            row = self.db.execute(
                "SELECT data FROM answers WHERE key = ? AND saved_at > ?",
                (key, time.time() - KEEP_SECONDS),
            ).fetchone()
        return json.loads(row[0]) if row else None

    def _put(self, key: str, data: Any) -> None:
        with self.lock, self.db:
            self.db.execute(
                "INSERT OR REPLACE INTO answers VALUES (?, ?, ?)",
                (key, json.dumps(data), time.time()),
            )
