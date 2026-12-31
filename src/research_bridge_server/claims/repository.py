"""Reads and writes claims."""

from collections.abc import Collection, Sequence
from typing import Any

from sqlalchemy import Connection, Row, Select, func, insert, select, update

from research_bridge_server.database.queries import is_one_of
from research_bridge_server.database.tables.claims import claims_table


class ClaimRepository:
    """Claims of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_rows(self, project_ids: Collection[str]) -> Sequence[Row[tuple[Any, ...]]]:
        """Return the claim rows of these projects, newest first."""
        return self._connection.execute(
            select(claims_table)
            .where(claims_table.c.organization_id == self._organization_id)
            .where(is_one_of(claims_table.c.project_id, project_ids))
            .order_by(claims_table.c.created_at.desc(), claims_table.c.id.desc())
        ).all()

    def find_row(self, claim_id: str, *, lock: bool = False) -> Row[tuple[Any, ...]] | None:
        """Return one claim row, or None if missing."""
        query: Select[tuple[Any, ...]] = (
            select(claims_table)
            .where(claims_table.c.organization_id == self._organization_id)
            .where(claims_table.c.id == claim_id)
        )
        return self._connection.execute(query.with_for_update() if lock else query).first()

    def count_in_project(self, project_id: str, claim_ids: Collection[str]) -> int:
        """Count how many of these claims the project has."""
        found = self._connection.scalar(
            select(func.count())
            .select_from(claims_table)
            .where(claims_table.c.organization_id == self._organization_id)
            .where(claims_table.c.project_id == project_id)
            .where(is_one_of(claims_table.c.id, claim_ids))
        )
        return int(found or 0)

    def add(self, values: dict[str, object]) -> None:
        """Insert a new claim."""
        self._connection.execute(
            insert(claims_table).values(organization_id=self._organization_id, **values)
        )

    def save(
        self,
        claim_id: str,
        text: str,
        question_id: str | None,
        state: str,
        expected_version: int,
    ) -> bool:
        """Update a claim if its version matches."""
        result = self._connection.execute(
            update(claims_table)
            .where(claims_table.c.organization_id == self._organization_id)
            .where(claims_table.c.id == claim_id)
            .where(claims_table.c.version == expected_version)
            .values(
                text=text,
                question_id=question_id,
                state=state,
                version=expected_version + 1,
            )
        )
        return result.rowcount == 1
