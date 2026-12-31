"""Saved OpenAlex answers, so repeat visits are fast and use no allowance."""

import asyncio
import json
import time
from dbm import sqlite3 as key_value_file
from typing import Any, Protocol

KEEP_SECONDS = 7 * 24 * 60 * 60


class Cache(Protocol):
    """Where answers are saved. `FileCache` is the one we provide."""

    async def get(self, key: str) -> Any | None:
        """Return the saved answer, or None if there is none or it is too old."""

    async def put(self, key: str, data: Any) -> None:
        """Save an answer that can be written as JSON."""


class FileCache:
    """Keeps answers for 7 days in one file. It is open only while it is used."""

    def __init__(self, path: str) -> None:
        self._path = path

    async def get(self, key: str) -> Any | None:
        """Return the saved answer, or None if there is none or it is too old."""
        return await asyncio.to_thread(self._get, key)

    async def put(self, key: str, data: Any) -> None:
        """Save an answer, replacing an older one."""
        await asyncio.to_thread(self._put, key, data)

    def _get(self, key: str) -> Any | None:
        with key_value_file.open(self._path, "c") as answers:
            saved = answers.get(key.encode())
        if saved is None:
            return None
        saved_at, data = json.loads(saved)
        return data if saved_at > time.time() - KEEP_SECONDS else None

    def _put(self, key: str, data: Any) -> None:
        saved = json.dumps([time.time(), data])
        with key_value_file.open(self._path, "c") as answers:
            answers[key.encode()] = saved.encode()
