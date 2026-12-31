"""Reads and writes manuscripts, sections, section claims and authors."""

from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from sqlalchemy import (
    Connection,
    Row,
    Select,
    delete,
    insert,
    select,
    update,
)

from research_bridge_server.database.tables.manuscripts import (
    manuscript_authors_table,
    manuscript_section_claims_table,
    manuscript_sections_table,
    manuscripts_table,
)
from research_bridge_server.manuscripts.models import (
    ManuscriptAuthor,
    ManuscriptSection,
    SectionState,
)


class ManuscriptRepository:
    """Repository of manuscripts. It sees only one organization."""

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

    def add_manuscript(self, values: dict[str, object]) -> None:
        """Insert a manuscript row."""
        self._connection.execute(
            insert(manuscripts_table).values(organization_id=self._organization_id, **values)
        )

    def save_manuscript(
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

    def sections_for(self, manuscript_ids: Sequence[str]) -> dict[str, list[ManuscriptSection]]:
        """Return sections grouped by manuscript_id, ordered by position."""
        if not manuscript_ids:
            return {}
        rows = self._connection.execute(
            select(manuscript_sections_table)
            .where(manuscript_sections_table.c.organization_id == self._organization_id)
            .where(manuscript_sections_table.c.manuscript_id.in_(manuscript_ids))
            .order_by(
                manuscript_sections_table.c.position.asc(), manuscript_sections_table.c.id.asc()
            )
        ).all()
        claims_map = self._claims_for_sections([row.id for row in rows])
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

    def find_section_row(self, manuscript_id: str, section_id: str) -> Row[tuple[Any, ...]] | None:
        """Return one section row inside a manuscript."""
        return self._connection.execute(
            select(manuscript_sections_table)
            .where(manuscript_sections_table.c.organization_id == self._organization_id)
            .where(manuscript_sections_table.c.manuscript_id == manuscript_id)
            .where(manuscript_sections_table.c.id == section_id)
        ).first()

    def add_section(self, values: dict[str, object]) -> None:
        """Insert a section row."""
        self._connection.execute(
            insert(manuscript_sections_table).values(
                organization_id=self._organization_id, **values
            )
        )

    def save_section(self, section_id: str, values: dict[str, object]) -> None:
        """Update a section row."""
        self._connection.execute(
            update(manuscript_sections_table)
            .where(manuscript_sections_table.c.organization_id == self._organization_id)
            .where(manuscript_sections_table.c.id == section_id)
            .values(**values)
        )

    def replace_section_claims(
        self, project_id: str, section_id: str, claim_ids: Sequence[str]
    ) -> None:
        """Replace all claims linked to a section."""
        self._connection.execute(
            delete(manuscript_section_claims_table)
            .where(manuscript_section_claims_table.c.organization_id == self._organization_id)
            .where(manuscript_section_claims_table.c.section_id == section_id)
        )
        for claim_id in dict.fromkeys(claim_ids):
            self._connection.execute(
                insert(manuscript_section_claims_table).values(
                    organization_id=self._organization_id,
                    project_id=project_id,
                    section_id=section_id,
                    claim_id=claim_id,
                )
            )

    def delete_section(self, section_id: str) -> None:
        """Delete a section row."""
        self._connection.execute(
            delete(manuscript_sections_table)
            .where(manuscript_sections_table.c.organization_id == self._organization_id)
            .where(manuscript_sections_table.c.id == section_id)
        )

    def authors_for(self, manuscript_ids: Sequence[str]) -> dict[str, list[ManuscriptAuthor]]:
        """Return authors grouped by manuscript_id, ordered by position."""
        if not manuscript_ids:
            return {}
        rows = self._connection.execute(
            select(manuscript_authors_table)
            .where(manuscript_authors_table.c.organization_id == self._organization_id)
            .where(manuscript_authors_table.c.manuscript_id.in_(manuscript_ids))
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

    def find_author_row(self, manuscript_id: str, author_id: str) -> Row[tuple[Any, ...]] | None:
        """Return one author row inside a manuscript."""
        return self._connection.execute(
            select(manuscript_authors_table)
            .where(manuscript_authors_table.c.organization_id == self._organization_id)
            .where(manuscript_authors_table.c.manuscript_id == manuscript_id)
            .where(manuscript_authors_table.c.id == author_id)
        ).first()

    def add_author(self, values: dict[str, object]) -> None:
        """Insert an author row."""
        self._connection.execute(
            insert(manuscript_authors_table).values(organization_id=self._organization_id, **values)
        )

    def save_author(self, author_id: str, values: dict[str, object]) -> None:
        """Update an author row."""
        self._connection.execute(
            update(manuscript_authors_table)
            .where(manuscript_authors_table.c.organization_id == self._organization_id)
            .where(manuscript_authors_table.c.id == author_id)
            .values(**values)
        )

    def delete_author(self, author_id: str) -> None:
        """Delete an author row."""
        self._connection.execute(
            delete(manuscript_authors_table)
            .where(manuscript_authors_table.c.organization_id == self._organization_id)
            .where(manuscript_authors_table.c.id == author_id)
        )

    def _claims_for_sections(self, section_ids: Sequence[str]) -> dict[str, list[str]]:
        if not section_ids:
            return {}
        rows = self._connection.execute(
            select(
                manuscript_section_claims_table.c.section_id,
                manuscript_section_claims_table.c.claim_id,
            )
            .where(manuscript_section_claims_table.c.organization_id == self._organization_id)
            .where(manuscript_section_claims_table.c.section_id.in_(section_ids))
            .order_by(manuscript_section_claims_table.c.claim_id.asc())
        )
        grouped: dict[str, list[str]] = defaultdict(list)
        for row in rows:
            grouped[row.section_id].append(row.claim_id)
        return grouped
