"""Permanent removal of projects whose 30-day recovery window has passed."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

from sqlalchemy import Engine
from sqlalchemy.exc import SQLAlchemyError

from research_bridge_server.projects.purge_repository import PurgeRepository

logger = logging.getLogger(__name__)

RECOVERY_DAYS = 30


def purge_expired_projects(engine: Engine, now: datetime) -> list[str]:
    """Delete projects that were soft-deleted at least 30 days ago.

    Writes one log line per purged project with its ID only, never its name.
    """
    with engine.begin() as connection:
        store = PurgeRepository(connection)
        expired = store.list_deleted_before(now - timedelta(days=RECOVERY_DAYS))
        if expired:
            store.delete_for_good(expired)
    for project_id in expired:
        logger.info("expired project removed: %s", project_id)
    return expired


@asynccontextmanager
async def daily_purge(engine: Engine) -> AsyncIterator[None]:
    """Purge expired projects at startup and once a day while the server runs."""
    purge_expired_projects(engine, datetime.now().astimezone())
    engine.dispose()

    async def loop() -> None:
        while True:
            await asyncio.sleep(86_400)
            try:
                # In a thread: it waits for requests, which need this loop to finish.
                await asyncio.to_thread(purge_expired_projects, engine, datetime.now().astimezone())
            except SQLAlchemyError:
                logger.error("removing expired projects failed. It is tried again tomorrow")  # noqa: TRY400

    task = asyncio.create_task(loop())
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
