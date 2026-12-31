"""Reads and writes project papers."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import Connection, Row, Select, delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as insert_or_skip

from research_bridge_server.database.queries import is_one_of
from research_bridge_server.database.tables.project_papers import (
    paper_notes_table,
    project_papers_table,
)
from research_bridge_server.project_papers.models import ProjectPaper


class PaperRepository:
    """Project papers of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_all(self, project_id: str) -> Sequence[ProjectPaper]:
        """Return every paper in a project, newest first."""
        query = (
            select(project_papers_table)
            .where(project_papers_table.c.organization_id == self._organization_id)
            .where(project_papers_table.c.project_id == project_id)
            .order_by(project_papers_table.c.added_at.desc(), project_papers_table.c.id.desc())
        )
        rows = self._connection.execute(query).all()
        counts = self._note_counts([row.id for row in rows])
        return [_to_paper(row, counts.get(row.id, 0)) for row in rows]

    def find(self, paper_id: str, *, lock: bool = False) -> ProjectPaper | None:
        """Return one project paper, or None if missing in this organization."""
        query: Select[tuple[Any, ...]] = (
            select(project_papers_table)
            .where(project_papers_table.c.organization_id == self._organization_id)
            .where(project_papers_table.c.id == paper_id)
        )
        row = self._connection.execute(query.with_for_update() if lock else query).first()
        if row is None:
            return None
        counts = self._note_counts([row.id])
        return _to_paper(row, counts.get(row.id, 0))

    def has_doi(self, project_id: str, doi: str) -> bool:
        """Return True if the DOI is already in the project."""
        found = self._connection.scalar(
            select(project_papers_table.c.id)
            .where(project_papers_table.c.organization_id == self._organization_id)
            .where(project_papers_table.c.project_id == project_id)
            .where(project_papers_table.c.doi == doi)
        )
        return found is not None

    def add(self, paper: ProjectPaper) -> bool:
        """Save a new paper. Returns False if the DOI is already in the project."""
        statement = (
            insert_or_skip(project_papers_table)
            .values(
                id=paper.id,
                organization_id=self._organization_id,
                project_id=paper.project_id,
                title=paper.title,
                authors=list(paper.authors),
                year=paper.year,
                venue=paper.venue,
                doi=paper.doi,
                licence=paper.licence,
                source=paper.source,
                record_id=paper.record_id,
                fetched_at=paper.fetched_at,
                question_id=paper.question_id,
                added_at=paper.added_at,
                retracted=paper.retracted,
                suggested_by=paper.suggested_by,
                version=paper.version,
            )
            .on_conflict_do_nothing(index_elements=["project_id", "doi"])
        )
        return self._connection.scalar(statement.returning(project_papers_table.c.id)) is not None

    def save(self, paper: ProjectPaper, expected_version: int) -> bool:
        """Write mutable paper fields. Returns False if the version is old."""
        result = self._connection.execute(
            update(project_papers_table)
            .where(project_papers_table.c.organization_id == self._organization_id)
            .where(project_papers_table.c.id == paper.id)
            .where(project_papers_table.c.version == expected_version)
            .values(question_id=paper.question_id, version=paper.version)
        )
        return result.rowcount == 1

    def delete(self, paper_id: str) -> None:
        """Delete a paper and any cascading notes."""
        self._connection.execute(
            delete(project_papers_table)
            .where(project_papers_table.c.organization_id == self._organization_id)
            .where(project_papers_table.c.id == paper_id)
        )

    def _note_counts(self, paper_ids: Sequence[str]) -> dict[str, int]:
        if not paper_ids:
            return {}
        rows = self._connection.execute(
            select(paper_notes_table.c.paper_id, func.count())
            .where(paper_notes_table.c.organization_id == self._organization_id)
            .where(is_one_of(paper_notes_table.c.paper_id, paper_ids))
            .group_by(paper_notes_table.c.paper_id)
        )
        return {row[0]: int(row[1]) for row in rows}


def _to_paper(row: Row[tuple[Any, ...]], note_count: int) -> ProjectPaper:
    return ProjectPaper(
        id=row.id,
        project_id=row.project_id,
        title=row.title,
        authors=tuple(row.authors),
        year=row.year,
        venue=row.venue,
        doi=row.doi,
        licence=row.licence,
        source=row.source,
        record_id=row.record_id,
        fetched_at=row.fetched_at,
        question_id=row.question_id,
        note_count=note_count,
        added_at=row.added_at,
        version=row.version,
        retracted=bool(row.retracted),
        suggested_by=row.suggested_by,
    )
