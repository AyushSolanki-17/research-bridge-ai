"""Permanent removal of projects whose 30-day recovery window has passed."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta

from sqlalchemy import Engine, text
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)

RECOVERY_DAYS = 30

# Every table with a project_id column, ordered children-before-parents.
# A test checks information_schema so no new table is forgotten.
PROJECT_TABLES: tuple[str, ...] = (
    "manuscript_section_claims",
    "manuscript_authors",
    "manuscript_sections",
    "manuscripts",
    "claim_proofs",
    "claims",
    "run_answer",
    "run_file",
    "run_result",
    "run_event",
    "run",
    "script_key",
    "experiment_plan_versions",
    "experiments",
    "links",
    "paper_notes",
    "project_papers",
    "decisions",
    "hypotheses",
    "questions",
    "agent_questions",
    "agent_suggestions",
    "agent_activity",
    "agent_attempts",
    "agent_tasks",
    "ticket_comments",
    "ticket_history",
    "ticket_needs",
    "tickets",
    "epics",
    "sprints",
    "milestones",
)

_FINAL_TRIGGERS: dict[str, str] = {
    "decisions": "decisions_are_final",
    "ticket_history": "ticket_history_is_final",
}


def purge_expired_projects(engine: Engine, now: datetime) -> list[str]:
    """Delete projects that were soft-deleted at least 30 days ago.

    Writes one log line per purged project with its ID only, never its name.
    """
    cutoff = now - timedelta(days=RECOVERY_DAYS)
    purged: list[str] = []
    with engine.begin() as connection:
        expired = connection.execute(
            text("SELECT id FROM projects WHERE state = 'deleted' AND deleted_at <= :cutoff"),
            {"cutoff": cutoff},
        ).all()
        if not expired:
            return []
        ids = [row.id for row in expired]
        for table, trigger in _FINAL_TRIGGERS.items():
            connection.execute(text(f"ALTER TABLE {table} DISABLE TRIGGER {trigger}"))
        try:
            connection.execute(
                text(
                    "DELETE FROM run_result_version WHERE result_id IN "
                    "(SELECT id FROM run_result WHERE project_id = ANY(:ids))"
                ),
                {"ids": ids},
            )
            for table in PROJECT_TABLES:
                statement = text(f"DELETE FROM {table} WHERE project_id = ANY(:ids)")  # noqa: S608
                connection.execute(statement, {"ids": ids})
            connection.execute(
                text("DELETE FROM projects WHERE id = ANY(:ids)"),
                {"ids": ids},
            )
        finally:
            for table, trigger in _FINAL_TRIGGERS.items():
                connection.execute(text(f"ALTER TABLE {table} ENABLE TRIGGER {trigger}"))
        for project_id in ids:
            logger.info("expired project removed: %s", project_id)
            purged.append(project_id)
    return purged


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
