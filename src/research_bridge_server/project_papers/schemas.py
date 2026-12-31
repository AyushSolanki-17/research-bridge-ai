"""Requests and responses of project papers."""

from datetime import datetime
from typing import NotRequired, TypedDict

from pydantic import BaseModel, with_config

from research_bridge_server.core.schemas import STRICT, Name, RequiredText
from research_bridge_server.project_papers.models import PaperNote, ProjectPaper


@with_config(STRICT)
class CreateProjectPaperRequest(TypedDict):
    """A paper to add to a project by DOI."""

    doi: RequiredText
    question_id: NotRequired[RequiredText | None]


@with_config(STRICT)
class UpdateProjectPaperRequest(TypedDict, total=False):
    """Only the fields to change on a project paper."""

    question_id: RequiredText | None
    version: int


@with_config(STRICT)
class CreateNoteRequest(TypedDict):
    """A new note on a project paper."""

    text: RequiredText
    page: NotRequired[Name | None]


@with_config(STRICT)
class UpdateNoteRequest(TypedDict, total=False):
    """Only the fields to change on a note."""

    text: RequiredText
    page: Name | None
    version: int


class PaperResponse(BaseModel):
    """A project paper as a caller gets it."""

    id: str
    title: str | None
    authors: list[str]
    year: int | None
    venue: str | None
    doi: str
    licence: str | None
    source: str
    record_id: str
    fetched_at: datetime
    question_id: str | None
    note_count: int
    added_at: datetime
    version: int
    suggested_by: str | None

    @classmethod
    def of(cls, paper: ProjectPaper) -> "PaperResponse":
        """Build the answer for a project paper."""
        return cls(
            id=paper.id,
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
            note_count=paper.note_count,
            added_at=paper.added_at,
            version=paper.version,
            suggested_by=paper.suggested_by,
        )


class NoteResponse(BaseModel):
    """A note as a caller gets it."""

    id: str
    text: str
    page: str | None
    made_by: str
    made_at: datetime
    version: int

    @classmethod
    def of(cls, note: PaperNote) -> "NoteResponse":
        """Build the answer for a note."""
        return cls(
            id=note.id,
            text=note.text,
            page=note.page,
            made_by=note.made_by,
            made_at=note.made_at,
            version=note.version,
        )
