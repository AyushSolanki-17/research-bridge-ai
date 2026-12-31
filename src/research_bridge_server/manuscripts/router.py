"""The web addresses of manuscripts, sections and authors."""

from fastapi import APIRouter

from research_bridge_server.manuscripts.dependencies import Authors, Manuscripts, Sections
from research_bridge_server.manuscripts.schemas import (
    CreateAuthorRequest,
    CreateManuscriptRequest,
    CreateSectionRequest,
    ManuscriptResponse,
    UpdateAuthorRequest,
    UpdateManuscriptRequest,
    UpdateSectionRequest,
)

router = APIRouter(prefix="/api", tags=["manuscripts"])


@router.get("/projects/{project_id}/manuscripts")
def list_manuscripts(project_id: str, manuscripts: Manuscripts) -> list[ManuscriptResponse]:
    """Every manuscript of a project, newest first."""
    return [ManuscriptResponse.of(item) for item in manuscripts.list_all(project_id)]


@router.post("/projects/{project_id}/manuscripts", status_code=201)
def create_manuscript(
    project_id: str, new: CreateManuscriptRequest, manuscripts: Manuscripts
) -> ManuscriptResponse:
    """Create a paper plan."""
    return ManuscriptResponse.of(manuscripts.create(project_id, new))


@router.get("/manuscripts/{manuscript_id}")
def show_manuscript(manuscript_id: str, manuscripts: Manuscripts) -> ManuscriptResponse:
    """One manuscript with sections, authors, deadline and checks."""
    return ManuscriptResponse.of(manuscripts.find(manuscript_id))


@router.patch("/manuscripts/{manuscript_id}")
def change_manuscript(
    manuscript_id: str, changes: UpdateManuscriptRequest, manuscripts: Manuscripts
) -> ManuscriptResponse:
    """Change only the fields that are sent."""
    return ManuscriptResponse.of(manuscripts.change(manuscript_id, changes))


@router.post("/manuscripts/{manuscript_id}/sections", status_code=201)
def add_section(
    manuscript_id: str, new: CreateSectionRequest, sections: Sections
) -> ManuscriptResponse:
    """Add a section to a manuscript."""
    return ManuscriptResponse.of(sections.add(manuscript_id, new))


@router.patch("/manuscripts/{manuscript_id}/sections/{section_id}")
def change_section(
    manuscript_id: str, section_id: str, changes: UpdateSectionRequest, sections: Sections
) -> ManuscriptResponse:
    """Change a section."""
    return ManuscriptResponse.of(sections.change(manuscript_id, section_id, changes))


@router.delete("/manuscripts/{manuscript_id}/sections/{section_id}")
def delete_section(manuscript_id: str, section_id: str, sections: Sections) -> ManuscriptResponse:
    """Remove a section from a manuscript."""
    return ManuscriptResponse.of(sections.delete(manuscript_id, section_id))


@router.post("/manuscripts/{manuscript_id}/authors", status_code=201)
def add_author(
    manuscript_id: str, new: CreateAuthorRequest, authors: Authors
) -> ManuscriptResponse:
    """Add an author to a manuscript."""
    return ManuscriptResponse.of(authors.add(manuscript_id, new))


@router.patch("/manuscripts/{manuscript_id}/authors/{author_id}")
def change_author(
    manuscript_id: str, author_id: str, changes: UpdateAuthorRequest, authors: Authors
) -> ManuscriptResponse:
    """Change an author."""
    return ManuscriptResponse.of(authors.change(manuscript_id, author_id, changes))


@router.delete("/manuscripts/{manuscript_id}/authors/{author_id}")
def delete_author(manuscript_id: str, author_id: str, authors: Authors) -> ManuscriptResponse:
    """Remove an author from a manuscript."""
    return ManuscriptResponse.of(authors.delete(manuscript_id, author_id))
