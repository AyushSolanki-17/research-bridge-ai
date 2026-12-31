"""Saved OpenAlex answers, so repeat visits are fast and use no allowance."""

import asyncio
import json
import time
from typing import Any, Protocol

from sqlalchemy import URL, Column, Float, MetaData, Table, Text, create_engine, select
from sqlalchemy.dialects.sqlite import insert

KEEP_SECONDS = 7 * 24 * 60 * 60

# This file is only a cache. It has its own tables, apart from those of the server.
_metadata = MetaData()
_answers = Table(
    "answers",
    _metadata,
    Column("key", Text, primary_key=True),
    Column("data", Text),
    Column("saved_at", Float),
)


class Cache(Protocol):
    """Where answers are saved. `FileCache` is the one we provide."""

    async def get(self, key: str) -> Any | None:
        """Return the saved answer, or None if there is none or it is too old."""

    async def put(self, key: str, data: Any) -> None:
        """Save an answer that can be written as JSON."""


class FileCache:
    """Keeps answers for 7 days in one SQLite file."""

    def __init__(self, path: str) -> None:
        self._engine = create_engine(URL.create("sqlite", database=path))
        _metadata.create_all(self._engine)

    async def get(self, key: str) -> Any | None:
        """Return the saved answer, or None if there is none or it is too old."""
        return await asyncio.to_thread(self._get, key)

    async def put(self, key: str, data: Any) -> None:
        """Save an answer, replacing an older one."""
        await asyncio.to_thread(self._put, key, data)

    def close(self) -> None:
        """Close the file. Call this once, when the server stops."""
        self._engine.dispose()

    def _get(self, key: str) -> Any | None:
        query = (
            select(_answers.c.data)
            .where(_answers.c.key == key)
            .where(_answers.c.saved_at > time.time() - KEEP_SECONDS)
        )
        with self._engine.connect() as connection:
            data = connection.scalar(query)
        return None if data is None else json.loads(data)

    def _put(self, key: str, data: Any) -> None:
        values = {"data": json.dumps(data), "saved_at": time.time()}
        statement = insert(_answers).values(key=key, **values)
        with self._engine.begin() as connection:
            connection.execute(
                statement.on_conflict_do_update(index_elements=[_answers.c.key], set_=values)
            )
