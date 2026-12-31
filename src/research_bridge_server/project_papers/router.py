"""The web addresses of project papers and notes."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel

from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.paper_search.router import Papers
from research_bridge_server.project_papers.models import PaperNote, ProjectPaper
from research_bridge_server.project_papers.schemas import (
    NewNote,
    NewProjectPaper,
    NoteChanges,
    ProjectPaperChanges,
)
from research_bridge_server.project_papers.service import LibraryService
from research_bridge_server.projects.router import Projects
from research_bridge_server.research.router import Research

router = APIRouter(prefix="/api", tags=["library"])


class PaperAnswer(BaseModel):
    """A project paper as the web app shows it."""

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
    def of(cls, paper: ProjectPaper) -> "PaperAnswer":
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


class NoteAnswer(BaseModel):
    """A note as the web app shows it."""

    id: str
    text: str
    page: str | None
    made_by: str
    made_at: datetime
    version: int

    @classmethod
    def of(cls, note: PaperNote) -> "NoteAnswer":
        """Build the answer for a note."""
        return cls(
            id=note.id,
            text=note.text,
            page=note.page,
            made_by=note.made_by,
            made_at=note.made_at,
            version=note.version,
        )


def library_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    research: Research,
) -> LibraryService:
    """Give a route, or another area, the service for this request."""
    return LibraryService(transaction, person, now, projects, research)


type Library = Annotated[LibraryService, Depends(library_service)]


@router.get("/projects/{project_id}/papers")
def list_papers(project_id: str, library: Library) -> list[PaperAnswer]:
    """Every paper in a project, newest first."""
    return [PaperAnswer.of(item) for item in library.list_papers(project_id)]


@router.post("/projects/{project_id}/papers", status_code=201)
async def add_paper(
    project_id: str, new: NewProjectPaper, library: Library, openalex: Papers
) -> PaperAnswer:
    """Look up a paper by DOI in OpenAlex and add it to the project."""
    return PaperAnswer.of(await library.add_paper(project_id, new, openalex))


@router.get("/project-papers/{paper_id}")
def show_paper(paper_id: str, library: Library) -> PaperAnswer:
    """One project paper."""
    return PaperAnswer.of(library.find_paper(paper_id))


@router.patch("/project-papers/{paper_id}")
def change_paper(paper_id: str, changes: ProjectPaperChanges, library: Library) -> PaperAnswer:
    """Link or unlink a paper to a research question."""
    return PaperAnswer.of(library.change_paper(paper_id, changes))


@router.delete("/project-papers/{paper_id}", status_code=204)
def delete_paper(paper_id: str, library: Library, with_notes: bool = False) -> Response:
    """Delete a paper. Pass ?with_notes=true if it has notes."""
    library.delete_paper(paper_id, with_notes=with_notes)
    return Response(status_code=204)


@router.get("/project-papers/{paper_id}/notes")
def list_notes(paper_id: str, library: Library) -> list[NoteAnswer]:
    """Every note on a paper, newest first."""
    return [NoteAnswer.of(item) for item in library.list_notes(paper_id)]


@router.post("/project-papers/{paper_id}/notes", status_code=201)
def add_note(paper_id: str, new: NewNote, library: Library) -> NoteAnswer:
    """Add a note to a project paper."""
    return NoteAnswer.of(library.add_note(paper_id, new))


@router.patch("/notes/{note_id}")
def change_note(note_id: str, changes: NoteChanges, library: Library) -> NoteAnswer:
    """Change only the fields that are sent."""
    return NoteAnswer.of(library.change_note(note_id, changes))


@router.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: str, library: Library) -> Response:
    """Delete a note."""
    library.delete_note(note_id)
    return Response(status_code=204)
