"""Reads and writes project papers and their notes."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import (
    Connection,
    Row,
    Select,
    delete,
    func,
    insert,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as insert_or_skip

from research_bridge_server.database.tables.project_papers import (
    paper_notes_table,
    project_papers_table,
)
from research_bridge_server.project_papers.models import PaperNote, ProjectPaper

# The migrations own the full definition. This names only what the queries use.


class LibraryRepository:
    """Repository of project papers and notes. It sees only one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_papers(self, project_id: str) -> Sequence[ProjectPaper]:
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

    def find_paper(self, paper_id: str, *, lock: bool = False) -> ProjectPaper | None:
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

    def add_paper(self, paper: ProjectPaper) -> bool:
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

    def save_paper(self, paper: ProjectPaper, expected_version: int) -> bool:
        """Write mutable paper fields. Returns False if the version is old."""
        result = self._connection.execute(
            update(project_papers_table)
            .where(project_papers_table.c.organization_id == self._organization_id)
            .where(project_papers_table.c.id == paper.id)
            .where(project_papers_table.c.version == expected_version)
            .values(question_id=paper.question_id, version=paper.version)
        )
        return result.rowcount == 1

    def delete_paper(self, paper_id: str) -> None:
        """Delete a paper and any cascading notes."""
        self._connection.execute(
            delete(project_papers_table)
            .where(project_papers_table.c.organization_id == self._organization_id)
            .where(project_papers_table.c.id == paper_id)
        )

    def list_notes(self, paper_id: str) -> Sequence[PaperNote]:
        """Return every note on a paper, newest first."""
        query = (
            select(paper_notes_table)
            .where(paper_notes_table.c.organization_id == self._organization_id)
            .where(paper_notes_table.c.paper_id == paper_id)
            .order_by(paper_notes_table.c.made_at.desc(), paper_notes_table.c.id.desc())
        )
        return [_to_note(row) for row in self._connection.execute(query)]

    def find_note(self, note_id: str, *, lock: bool = False) -> PaperNote | None:
        """Return one note, or None if missing in this organization."""
        query: Select[tuple[Any, ...]] = (
            select(paper_notes_table)
            .where(paper_notes_table.c.organization_id == self._organization_id)
            .where(paper_notes_table.c.id == note_id)
        )
        row = self._connection.execute(query.with_for_update() if lock else query).first()
        return _to_note(row) if row else None

    def add_note(self, note: PaperNote) -> None:
        """Save a new note."""
        self._connection.execute(
            insert(paper_notes_table).values(
                id=note.id,
                organization_id=self._organization_id,
                project_id=note.project_id,
                paper_id=note.paper_id,
                text=note.text,
                page=note.page,
                made_by=note.made_by,
                made_at=note.made_at,
                version=note.version,
            )
        )

    def save_note(self, note: PaperNote, expected_version: int) -> bool:
        """Write a changed note. Returns False if the version is old."""
        result = self._connection.execute(
            update(paper_notes_table)
            .where(paper_notes_table.c.organization_id == self._organization_id)
            .where(paper_notes_table.c.id == note.id)
            .where(paper_notes_table.c.version == expected_version)
            .values(text=note.text, page=note.page, version=note.version)
        )
        return result.rowcount == 1

    def delete_note(self, note_id: str) -> None:
        """Delete one note."""
        self._connection.execute(
            delete(paper_notes_table)
            .where(paper_notes_table.c.organization_id == self._organization_id)
            .where(paper_notes_table.c.id == note_id)
        )

    def _note_counts(self, paper_ids: Sequence[str]) -> dict[str, int]:
        if not paper_ids:
            return {}
        rows = self._connection.execute(
            select(paper_notes_table.c.paper_id, func.count())
            .where(paper_notes_table.c.organization_id == self._organization_id)
            .where(paper_notes_table.c.paper_id.in_(paper_ids))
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


def _to_note(row: Row[tuple[Any, ...]]) -> PaperNote:
    return PaperNote(
        id=row.id,
        project_id=row.project_id,
        paper_id=row.paper_id,
        text=row.text,
        page=row.page,
        made_by=row.made_by,
        made_at=row.made_at,
        version=row.version,
    )
