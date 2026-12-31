"""Reads and writes what the last recount of a run found."""

from typing import Any

from sqlalchemy import Connection, select, update

from research_bridge_server.database.tables.runs import runs_table


class RecountRepository:
    """Recounts of one organization's runs."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def last_recount(self, run_id: str) -> dict[str, Any] | None:
        """Return what the last recount of this run found."""
        found = self._connection.scalar(
            select(runs_table.c.recount)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.id == run_id)
        )
        return dict(found) if isinstance(found, dict) else None

    def save_recount(self, run_id: str, recount: dict[str, Any]) -> None:
        """Save what a recount of this run found."""
        self._connection.execute(
            update(runs_table)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.id == run_id)
            .values(recount=recount)
        )
