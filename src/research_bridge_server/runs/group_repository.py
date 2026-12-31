"""Reads which runs repeat each other: those of one experiment or, without one, of one ticket."""

from collections.abc import Collection
from typing import Literal

from sqlalchemy import Connection, func, select

from research_bridge_server.database.queries import is_one_of
from research_bridge_server.database.tables.runs import runs_table
from research_bridge_server.runs.models import RunState


class GroupRepository:
    """Groups of one organization's runs."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def valid_runs(
        self, project_id: str, experiment_id: str | None, ticket_id: str | None
    ) -> list[str]:
        """Return IDs of non-invalid runs in the same experiment (or ticket if no experiment)."""
        query = (
            select(runs_table.c.id)
            .where(runs_table.c.organization_id == self._organization_id)
            .where(runs_table.c.project_id == project_id)
            .where(runs_table.c.state != "not_valid")
        )
        if experiment_id is not None:
            query = query.where(runs_table.c.experiment_id == experiment_id)
        elif ticket_id is not None:
            query = query.where(runs_table.c.ticket_id == ticket_id)
        else:
            return []
        return [str(row[0]) for row in self._connection.execute(query).all()]

    def count_valid_by(
        self, group: Literal["experiment_id", "ticket_id"], record_ids: Collection[str]
    ) -> dict[str, int]:
        """Count the runs of each of these experiments, or tickets, that are not marked invalid."""
        column = runs_table.c[group]
        rows = self._connection.execute(
            select(column, func.count())
            .where(runs_table.c.organization_id == self._organization_id)
            .where(is_one_of(column, record_ids))
            .where(runs_table.c.state != RunState.NOT_VALID.value)
            .group_by(column)
        )
        return {row[0]: int(row[1]) for row in rows}
