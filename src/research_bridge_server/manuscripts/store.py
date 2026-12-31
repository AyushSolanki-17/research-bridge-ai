"""Reads and writes manuscripts, sections, section claims and authors."""

from collections import defaultdict
from collections.abc import Sequence
from typing import Any

from sqlalchemy import (
    Column,
    Connection,
    DateTime,
    Integer,
    MetaData,
    Row,
    Select,
    Table,
    Text,
    delete,
    insert,
    select,
    update,
)

from research_bridge_server.manuscripts.models import (
    ManuscriptAuthor,
    ManuscriptSection,
    SectionState,
)

_metadata = MetaData()

_manuscripts = Table(
    "manuscripts",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("title", Text),
    Column("venue", Text),
    Column("state", Text),
    Column("milestone_id", Text),
    Column("version", Integer),
    Column("created_at", DateTime(timezone=True)),
    Column("created_by", Text),
)

_sections = Table(
    "manuscript_sections",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("manuscript_id", Text),
    Column("name", Text),
    Column("position", Integer),
    Column("state", Text),
)

_section_claims = Table(
    "manuscript_section_claims",
    _metadata,
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("section_id", Text),
    Column("claim_id", Text),
)

_authors = Table(
    "manuscript_authors",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("manuscript_id", Text),
    Column("name", Text),
    Column("position", Integer),
    Column("role", Text),
)


class ManuscriptStore:
    """Repository of manuscripts. It sees only one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_rows(self, project_id: str) -> Sequence[Row[tuple[Any, ...]]]:
        """Return manuscript rows for a project, newest first."""
        return self._connection.execute(
            select(_manuscripts)
            .where(_manuscripts.c.organization_id == self._organization_id)
            .where(_manuscripts.c.project_id == project_id)
            .order_by(_manuscripts.c.created_at.desc(), _manuscripts.c.id.desc())
        ).all()

    def find_row(self, manuscript_id: str, *, lock: bool = False) -> Row[tuple[Any, ...]] | None:
        """Return one manuscript row, or None if missing."""
        query: Select[tuple[Any, ...]] = (
            select(_manuscripts)
            .where(_manuscripts.c.organization_id == self._organization_id)
            .where(_manuscripts.c.id == manuscript_id)
        )
        return self._connection.execute(query.with_for_update() if lock else query).first()

    def add_manuscript(self, values: dict[str, object]) -> None:
        """Insert a manuscript row."""
        self._connection.execute(
            insert(_manuscripts).values(organization_id=self._organization_id, **values)
        )

    def save_manuscript(
        self,
        manuscript_id: str,
        values: dict[str, object],
        expected_version: int,
    ) -> bool:
        """Update a manuscript if its version matches."""
        result = self._connection.execute(
            update(_manuscripts)
            .where(_manuscripts.c.organization_id == self._organization_id)
            .where(_manuscripts.c.id == manuscript_id)
            .where(_manuscripts.c.version == expected_version)
            .values(version=expected_version + 1, **values)
        )
        return result.rowcount == 1

    def bump_version(self, manuscript_id: str) -> None:
        """Increment a manuscript's version after a section or author change."""
        self._connection.execute(
            update(_manuscripts)
            .where(_manuscripts.c.organization_id == self._organization_id)
            .where(_manuscripts.c.id == manuscript_id)
            .values(version=_manuscripts.c.version + 1)
        )

    def sections_for(self, manuscript_ids: Sequence[str]) -> dict[str, list[ManuscriptSection]]:
        """Return sections grouped by manuscript_id, ordered by position."""
        if not manuscript_ids:
            return {}
        rows = self._connection.execute(
            select(_sections)
            .where(_sections.c.organization_id == self._organization_id)
            .where(_sections.c.manuscript_id.in_(manuscript_ids))
            .order_by(_sections.c.position.asc(), _sections.c.id.asc())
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
            select(_sections)
            .where(_sections.c.organization_id == self._organization_id)
            .where(_sections.c.manuscript_id == manuscript_id)
            .where(_sections.c.id == section_id)
        ).first()

    def add_section(self, values: dict[str, object]) -> None:
        """Insert a section row."""
        self._connection.execute(
            insert(_sections).values(organization_id=self._organization_id, **values)
        )

    def save_section(self, section_id: str, values: dict[str, object]) -> None:
        """Update a section row."""
        self._connection.execute(
            update(_sections)
            .where(_sections.c.organization_id == self._organization_id)
            .where(_sections.c.id == section_id)
            .values(**values)
        )

    def replace_section_claims(
        self, project_id: str, section_id: str, claim_ids: Sequence[str]
    ) -> None:
        """Replace all claims linked to a section."""
        self._connection.execute(
            delete(_section_claims)
            .where(_section_claims.c.organization_id == self._organization_id)
            .where(_section_claims.c.section_id == section_id)
        )
        for claim_id in dict.fromkeys(claim_ids):
            self._connection.execute(
                insert(_section_claims).values(
                    organization_id=self._organization_id,
                    project_id=project_id,
                    section_id=section_id,
                    claim_id=claim_id,
                )
            )

    def delete_section(self, section_id: str) -> None:
        """Delete a section row."""
        self._connection.execute(
            delete(_sections)
            .where(_sections.c.organization_id == self._organization_id)
            .where(_sections.c.id == section_id)
        )

    def authors_for(self, manuscript_ids: Sequence[str]) -> dict[str, list[ManuscriptAuthor]]:
        """Return authors grouped by manuscript_id, ordered by position."""
        if not manuscript_ids:
            return {}
        rows = self._connection.execute(
            select(_authors)
            .where(_authors.c.organization_id == self._organization_id)
            .where(_authors.c.manuscript_id.in_(manuscript_ids))
            .order_by(_authors.c.position.asc(), _authors.c.id.asc())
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
            select(_authors)
            .where(_authors.c.organization_id == self._organization_id)
            .where(_authors.c.manuscript_id == manuscript_id)
            .where(_authors.c.id == author_id)
        ).first()

    def add_author(self, values: dict[str, object]) -> None:
        """Insert an author row."""
        self._connection.execute(
            insert(_authors).values(organization_id=self._organization_id, **values)
        )

    def save_author(self, author_id: str, values: dict[str, object]) -> None:
        """Update an author row."""
        self._connection.execute(
            update(_authors)
            .where(_authors.c.organization_id == self._organization_id)
            .where(_authors.c.id == author_id)
            .values(**values)
        )

    def delete_author(self, author_id: str) -> None:
        """Delete an author row."""
        self._connection.execute(
            delete(_authors)
            .where(_authors.c.organization_id == self._organization_id)
            .where(_authors.c.id == author_id)
        )

    def _claims_for_sections(self, section_ids: Sequence[str]) -> dict[str, list[str]]:
        if not section_ids:
            return {}
        rows = self._connection.execute(
            select(_section_claims.c.section_id, _section_claims.c.claim_id)
            .where(_section_claims.c.organization_id == self._organization_id)
            .where(_section_claims.c.section_id.in_(section_ids))
            .order_by(_section_claims.c.claim_id.asc())
        )
        grouped: dict[str, list[str]] = defaultdict(list)
        for row in rows:
            grouped[row.section_id].append(row.claim_id)
        return grouped
