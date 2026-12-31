"""Reads and writes epics and gathers their tickets."""

from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from sqlalchemy import (
    Connection,
    Row,
    Select,
    func,
    insert,
    select,
    update,
)

from research_bridge_server.database.tables.epics import epics_table
from research_bridge_server.database.tables.sprints import sprints_table
from research_bridge_server.database.tables.tickets import tickets_table


class EpicRepository:
    """Repository of epics. It sees only one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_rows(self, project_id: str) -> Sequence[Row[tuple[Any, ...]]]:
        """Return every epic row in a project, newest first."""
        return self._connection.execute(
            select(epics_table)
            .where(epics_table.c.organization_id == self._organization_id)
            .where(epics_table.c.project_id == project_id)
            .order_by(epics_table.c.number.desc(), epics_table.c.id.desc())
        ).all()

    def find_row(self, epic_id: str, *, lock: bool = False) -> Row[tuple[Any, ...]] | None:
        """Return one epic row, or None if missing."""
        query: Select[tuple[Any, ...]] = (
            select(epics_table)
            .where(epics_table.c.organization_id == self._organization_id)
            .where(epics_table.c.id == epic_id)
        )
        return self._connection.execute(query.with_for_update() if lock else query).first()

    def next_number(self, project_id: str) -> int:
        """Return the next epic number inside a project."""
        highest = self._connection.scalar(
            select(func.max(epics_table.c.number))
            .where(epics_table.c.organization_id == self._organization_id)
            .where(epics_table.c.project_id == project_id)
        )
        return int(highest or 0) + 1

    def add(self, values: dict[str, object]) -> None:
        """Insert a new epic row."""
        self._connection.execute(
            insert(epics_table).values(organization_id=self._organization_id, **values)
        )

    def save(self, epic_id: str, values: dict[str, object], expected_version: int) -> bool:
        """Update an epic row if its version matches."""
        result = self._connection.execute(
            update(epics_table)
            .where(epics_table.c.organization_id == self._organization_id)
            .where(epics_table.c.id == epic_id)
            .where(epics_table.c.version == expected_version)
            .values(version=expected_version + 1, **values)
        )
        return result.rowcount == 1

    def tickets_for(self, epic_ids: Sequence[str]) -> dict[str, list[Row[tuple[Any, ...]]]]:
        """Return ticket rows grouped by epic_id."""
        if not epic_ids:
            return {}
        rows = self._connection.execute(
            select(tickets_table)
            .where(tickets_table.c.organization_id == self._organization_id)
            .where(tickets_table.c.epic_id.in_(epic_ids))
            .order_by(tickets_table.c.number.asc())
        )
        grouped: dict[str, list[Row[tuple[Any, ...]]]] = defaultdict(list)
        for row in rows:
            grouped[row.epic_id].append(row)
        return grouped

    def sprint_info(self, project_id: str) -> dict[str, tuple[int, str]]:
        """Return {sprint_id: (position, title)} for a project."""
        rows = self._connection.execute(
            select(sprints_table.c.id, sprints_table.c.position, sprints_table.c.title)
            .where(sprints_table.c.organization_id == self._organization_id)
            .where(sprints_table.c.project_id == project_id)
        )
        return {row.id: (row.position, row.title) for row in rows}
