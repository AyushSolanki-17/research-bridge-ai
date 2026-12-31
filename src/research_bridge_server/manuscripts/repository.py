"""Reads and writes manuscripts."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import Connection, Row, Select, insert, select, update

from research_bridge_server.database.tables.manuscripts import manuscripts_table


class ManuscriptRepository:
    """Manuscripts of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_rows(self, project_id: str) -> Sequence[Row[tuple[Any, ...]]]:
        """Return manuscript rows for a project, newest first."""
        return self._connection.execute(
            select(manuscripts_table)
            .where(manuscripts_table.c.organization_id == self._organization_id)
            .where(manuscripts_table.c.project_id == project_id)
            .order_by(manuscripts_table.c.created_at.desc(), manuscripts_table.c.id.desc())
        ).all()

    def find_row(self, manuscript_id: str, *, lock: bool = False) -> Row[tuple[Any, ...]] | None:
        """Return one manuscript row, or None if missing."""
        query: Select[tuple[Any, ...]] = (
            select(manuscripts_table)
            .where(manuscripts_table.c.organization_id == self._organization_id)
            .where(manuscripts_table.c.id == manuscript_id)
        )
        return self._connection.execute(query.with_for_update() if lock else query).first()

    def add(self, values: dict[str, object]) -> None:
        """Insert a manuscript row."""
        self._connection.execute(
            insert(manuscripts_table).values(organization_id=self._organization_id, **values)
        )

    def save(
        self,
        manuscript_id: str,
        values: dict[str, object],
        expected_version: int,
    ) -> bool:
        """Update a manuscript if its version matches."""
        result = self._connection.execute(
            update(manuscripts_table)
            .where(manuscripts_table.c.organization_id == self._organization_id)
            .where(manuscripts_table.c.id == manuscript_id)
            .where(manuscripts_table.c.version == expected_version)
            .values(version=expected_version + 1, **values)
        )
        return result.rowcount == 1

    def bump_version(self, manuscript_id: str) -> None:
        """Increment a manuscript's version after a section or author change."""
        self._connection.execute(
            update(manuscripts_table)
            .where(manuscripts_table.c.organization_id == self._organization_id)
            .where(manuscripts_table.c.id == manuscript_id)
            .values(version=manuscripts_table.c.version + 1)
        )
