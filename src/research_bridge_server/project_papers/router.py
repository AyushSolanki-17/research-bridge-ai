"""The web addresses of project papers and notes."""

from fastapi import APIRouter, Response

from research_bridge_server.paper_search.router import Papers as PaperSource
from research_bridge_server.project_papers.dependencies import Notes, Papers
from research_bridge_server.project_papers.schemas import (
    CreateNoteRequest,
    CreateProjectPaperRequest,
    NoteResponse,
    PaperResponse,
    UpdateNoteRequest,
    UpdateProjectPaperRequest,
)

router = APIRouter(prefix="/api", tags=["library"])


@router.get("/projects/{project_id}/papers")
def list_papers(project_id: str, papers: Papers) -> list[PaperResponse]:
    """Every paper in a project, newest first."""
    return [PaperResponse.of(item) for item in papers.list_all(project_id)]


@router.post("/projects/{project_id}/papers", status_code=201)
async def add_paper(
    project_id: str, new: CreateProjectPaperRequest, papers: Papers, openalex: PaperSource
) -> PaperResponse:
    """Look up a paper by DOI in OpenAlex and add it to the project."""
    return PaperResponse.of(await papers.add(project_id, new, openalex))


@router.get("/project-papers/{paper_id}")
def show_paper(paper_id: str, papers: Papers) -> PaperResponse:
    """One project paper."""
    return PaperResponse.of(papers.find(paper_id))


@router.patch("/project-papers/{paper_id}")
def change_paper(
    paper_id: str, changes: UpdateProjectPaperRequest, papers: Papers
) -> PaperResponse:
    """Link or unlink a paper to a research question."""
    return PaperResponse.of(papers.change(paper_id, changes))


@router.delete("/project-papers/{paper_id}", status_code=204)
def delete_paper(paper_id: str, papers: Papers, with_notes: bool = False) -> Response:
    """Delete a paper. Pass ?with_notes=true if it has notes."""
    papers.delete(paper_id, with_notes=with_notes)
    return Response(status_code=204)


@router.get("/project-papers/{paper_id}/notes")
def list_notes(paper_id: str, notes: Notes) -> list[NoteResponse]:
    """Every note on a paper, newest first."""
    return [NoteResponse.of(item) for item in notes.list_all(paper_id)]


@router.post("/project-papers/{paper_id}/notes", status_code=201)
def add_note(paper_id: str, new: CreateNoteRequest, notes: Notes) -> NoteResponse:
    """Add a note to a project paper."""
    return NoteResponse.of(notes.add(paper_id, new))


@router.patch("/notes/{note_id}")
def change_note(note_id: str, changes: UpdateNoteRequest, notes: Notes) -> NoteResponse:
    """Change only the fields that are sent."""
    return NoteResponse.of(notes.change(note_id, changes))


@router.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: str, notes: Notes) -> Response:
    """Delete a note."""
    notes.delete(note_id)
    return Response(status_code=204)
