"""Reads and writes the sections of manuscripts and the claims placed in them."""

from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from sqlalchemy import Connection, Row, delete, insert, select, update

from research_bridge_server.database.queries import is_one_of
from research_bridge_server.database.tables.manuscripts import (
    manuscript_section_claims_table,
    manuscript_sections_table,
)
from research_bridge_server.manuscripts.models import ManuscriptSection, SectionState


class SectionRepository:
    """Sections of one organization's manuscripts."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def of_manuscripts(self, manuscript_ids: Sequence[str]) -> dict[str, list[ManuscriptSection]]:
        """Return sections grouped by manuscript_id, ordered by position."""
        if not manuscript_ids:
            return {}
        rows = self._connection.execute(
            select(manuscript_sections_table)
            .where(manuscript_sections_table.c.organization_id == self._organization_id)
            .where(is_one_of(manuscript_sections_table.c.manuscript_id, manuscript_ids))
            .order_by(
                manuscript_sections_table.c.position.asc(), manuscript_sections_table.c.id.asc()
            )
        ).all()
        claims_map = self._claims_of([row.id for row in rows])
        grouped: dict[str, list[ManuscriptSection]] = defaultdict(list)
        for row in rows:
            grouped[row.manuscript_id].append(
                ManuscriptSection(
                    id=row.id,
                    name=row.name,
                    order=row.position,
                    state=SectionState(row.state),
                    claims=tuple(claims_map.get(row.id, [])),
                )
            )
        return grouped

    def find_row(self, manuscript_id: str, section_id: str) -> Row[tuple[Any, ...]] | None:
        """Return one section row inside a manuscript."""
        return self._connection.execute(
            select(manuscript_sections_table)
            .where(manuscript_sections_table.c.organization_id == self._organization_id)
            .where(manuscript_sections_table.c.manuscript_id == manuscript_id)
            .where(manuscript_sections_table.c.id == section_id)
        ).first()

    def add(self, values: dict[str, object]) -> None:
        """Insert a section row."""
        self._connection.execute(
            insert(manuscript_sections_table).values(
                organization_id=self._organization_id, **values
            )
        )

    def save(self, section_id: str, values: dict[str, object]) -> None:
        """Update a section row."""
        self._connection.execute(
            update(manuscript_sections_table)
            .where(manuscript_sections_table.c.organization_id == self._organization_id)
            .where(manuscript_sections_table.c.id == section_id)
            .values(**values)
        )

    def place_claims(self, project_id: str, section_id: str, claim_ids: Sequence[str]) -> None:
        """Replace all claims linked to a section."""
        self._connection.execute(
            delete(manuscript_section_claims_table)
            .where(manuscript_section_claims_table.c.organization_id == self._organization_id)
            .where(manuscript_section_claims_table.c.section_id == section_id)
        )
        rows = [
            {
                "organization_id": self._organization_id,
                "project_id": project_id,
                "section_id": section_id,
                "claim_id": claim_id,
            }
            for claim_id in dict.fromkeys(claim_ids)
        ]
        if rows:
            self._connection.execute(insert(manuscript_section_claims_table), rows)

    def delete(self, section_id: str) -> None:
        """Delete a section row."""
        self._connection.execute(
            delete(manuscript_sections_table)
            .where(manuscript_sections_table.c.organization_id == self._organization_id)
            .where(manuscript_sections_table.c.id == section_id)
        )

    def _claims_of(self, section_ids: Sequence[str]) -> dict[str, list[str]]:
        if not section_ids:
            return {}
        rows = self._connection.execute(
            select(
                manuscript_section_claims_table.c.section_id,
                manuscript_section_claims_table.c.claim_id,
            )
            .where(manuscript_section_claims_table.c.organization_id == self._organization_id)
            .where(is_one_of(manuscript_section_claims_table.c.section_id, section_ids))
            .order_by(manuscript_section_claims_table.c.claim_id.asc())
        )
        grouped: dict[str, list[str]] = defaultdict(list)
        for row in rows:
            grouped[row.section_id].append(row.claim_id)
        return grouped
