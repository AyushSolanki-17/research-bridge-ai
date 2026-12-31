"""Reads and writes notes on papers."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import Connection, Row, Select, delete, insert, select, update

from research_bridge_server.database.tables.project_papers import (
    paper_notes_table,
)
from research_bridge_server.project_papers.models import PaperNote


class NoteRepository:
    """Notes on the papers of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def of_paper(self, paper_id: str) -> Sequence[PaperNote]:
        """Return every note on a paper, newest first."""
        query = (
            select(paper_notes_table)
            .where(paper_notes_table.c.organization_id == self._organization_id)
            .where(paper_notes_table.c.paper_id == paper_id)
            .order_by(paper_notes_table.c.made_at.desc(), paper_notes_table.c.id.desc())
        )
        return [_to_note(row) for row in self._connection.execute(query)]

    def find(self, note_id: str, *, lock: bool = False) -> PaperNote | None:
        """Return one note, or None if missing in this organization."""
        query: Select[tuple[Any, ...]] = (
            select(paper_notes_table)
            .where(paper_notes_table.c.organization_id == self._organization_id)
            .where(paper_notes_table.c.id == note_id)
        )
        row = self._connection.execute(query.with_for_update() if lock else query).first()
        return _to_note(row) if row else None

    def add(self, note: PaperNote) -> None:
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

    def save(self, note: PaperNote, expected_version: int) -> bool:
        """Write a changed note. Returns False if the version is old."""
        result = self._connection.execute(
            update(paper_notes_table)
            .where(paper_notes_table.c.organization_id == self._organization_id)
            .where(paper_notes_table.c.id == note.id)
            .where(paper_notes_table.c.version == expected_version)
            .values(text=note.text, page=note.page, version=note.version)
        )
        return result.rowcount == 1

    def delete(self, note_id: str) -> None:
        """Delete one note."""
        self._connection.execute(
            delete(paper_notes_table)
            .where(paper_notes_table.c.organization_id == self._organization_id)
            .where(paper_notes_table.c.id == note_id)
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
