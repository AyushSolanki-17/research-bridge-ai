"""Reads and writes the authors of manuscripts."""

from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from sqlalchemy import Connection, Row, delete, insert, select, update

from research_bridge_server.database.queries import is_one_of
from research_bridge_server.database.tables.manuscripts import manuscript_authors_table
from research_bridge_server.manuscripts.models import ManuscriptAuthor


class AuthorRepository:
    """Authors of one organization's manuscripts. Never log their names."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def of_manuscripts(self, manuscript_ids: Sequence[str]) -> dict[str, list[ManuscriptAuthor]]:
        """Return authors grouped by manuscript_id, ordered by position."""
        if not manuscript_ids:
            return {}
        rows = self._connection.execute(
            select(manuscript_authors_table)
            .where(manuscript_authors_table.c.organization_id == self._organization_id)
            .where(is_one_of(manuscript_authors_table.c.manuscript_id, manuscript_ids))
            .order_by(
                manuscript_authors_table.c.position.asc(), manuscript_authors_table.c.id.asc()
            )
        )
        grouped: dict[str, list[ManuscriptAuthor]] = defaultdict(list)
        for row in rows:
            grouped[row.manuscript_id].append(
                ManuscriptAuthor(
                    id=row.id,
                    name=row.name,
                    order=row.position,
                    role=row.role,
                )
            )
        return grouped

    def find_row(self, manuscript_id: str, author_id: str) -> Row[tuple[Any, ...]] | None:
        """Return one author row inside a manuscript."""
        return self._connection.execute(
            select(manuscript_authors_table)
            .where(manuscript_authors_table.c.organization_id == self._organization_id)
            .where(manuscript_authors_table.c.manuscript_id == manuscript_id)
            .where(manuscript_authors_table.c.id == author_id)
        ).first()

    def add(self, values: dict[str, object]) -> None:
        """Insert an author row."""
        self._connection.execute(
            insert(manuscript_authors_table).values(organization_id=self._organization_id, **values)
        )

    def save(self, author_id: str, values: dict[str, object]) -> None:
        """Update an author row."""
        self._connection.execute(
            update(manuscript_authors_table)
            .where(manuscript_authors_table.c.organization_id == self._organization_id)
            .where(manuscript_authors_table.c.id == author_id)
            .values(**values)
        )

    def delete(self, author_id: str) -> None:
        """Delete an author row."""
        self._connection.execute(
            delete(manuscript_authors_table)
            .where(manuscript_authors_table.c.organization_id == self._organization_id)
            .where(manuscript_authors_table.c.id == author_id)
        )
