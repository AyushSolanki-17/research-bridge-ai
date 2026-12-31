"""The web addresses of manuscripts, sections and authors."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from research_bridge_server.claims.router import Claims
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.manuscripts.models import Manuscript, ManuscriptState, SectionState
from research_bridge_server.manuscripts.schemas import (
    AuthorChanges,
    ManuscriptChanges,
    NewAuthor,
    NewManuscript,
    NewSection,
    SectionChanges,
)
from research_bridge_server.manuscripts.service import ManuscriptService
from research_bridge_server.projects.router import Projects

router = APIRouter(prefix="/api", tags=["manuscripts"])


class SectionAnswer(BaseModel):
    """One section as the web app shows it."""

    id: str
    name: str
    order: int
    state: SectionState
    claims: list[str]


class AuthorAnswer(BaseModel):
    """One author as the web app shows it."""

    id: str
    name: str
    order: int
    role: str


class CheckCountAnswer(BaseModel):
    """One readiness check count."""

    reason: str
    count: int


class ManuscriptAnswer(BaseModel):
    """A manuscript as the web app shows it."""

    id: str
    title: str
    venue: str
    state: ManuscriptState
    sections: list[SectionAnswer]
    authors: list[AuthorAnswer]
    deadline: date | None
    to_check: list[CheckCountAnswer]
    version: int

    @classmethod
    def of(cls, manuscript: Manuscript) -> "ManuscriptAnswer":
        """Build the answer for a manuscript."""
        return cls(
            id=manuscript.id,
            title=manuscript.title,
            venue=manuscript.venue,
            state=manuscript.state,
            sections=[
                SectionAnswer(
                    id=s.id,
                    name=s.name,
                    order=s.order,
                    state=s.state,
                    claims=list(s.claims),
                )
                for s in manuscript.sections
            ],
            authors=[
                AuthorAnswer(id=a.id, name=a.name, order=a.order, role=a.role)
                for a in manuscript.authors
            ],
            deadline=manuscript.deadline,
            to_check=[
                CheckCountAnswer(reason=c.reason, count=c.count) for c in manuscript.to_check
            ],
            version=manuscript.version,
        )


def manuscript_service(
    transaction: RequestTransaction,
    person: CurrentPerson,
    now: CurrentTime,
    projects: Projects,
    claims: Claims,
) -> ManuscriptService:
    """Give a route, or another area, the service for this request."""
    return ManuscriptService(transaction, person, now, projects, claims)


type Manuscripts = Annotated[ManuscriptService, Depends(manuscript_service)]


@router.get("/projects/{project_id}/manuscripts")
def list_manuscripts(project_id: str, manuscripts: Manuscripts) -> list[ManuscriptAnswer]:
    """Every manuscript of a project, newest first."""
    return [ManuscriptAnswer.of(item) for item in manuscripts.list_all(project_id)]


@router.post("/projects/{project_id}/manuscripts", status_code=201)
def create_manuscript(
    project_id: str, new: NewManuscript, manuscripts: Manuscripts
) -> ManuscriptAnswer:
    """Create a paper plan."""
    return ManuscriptAnswer.of(manuscripts.create(project_id, new))


@router.get("/manuscripts/{manuscript_id}")
def show_manuscript(manuscript_id: str, manuscripts: Manuscripts) -> ManuscriptAnswer:
    """One manuscript with sections, authors, deadline and checks."""
    return ManuscriptAnswer.of(manuscripts.find(manuscript_id))


@router.patch("/manuscripts/{manuscript_id}")
def change_manuscript(
    manuscript_id: str, changes: ManuscriptChanges, manuscripts: Manuscripts
) -> ManuscriptAnswer:
    """Change only the fields that are sent."""
    return ManuscriptAnswer.of(manuscripts.change(manuscript_id, changes))


@router.post("/manuscripts/{manuscript_id}/sections", status_code=201)
def add_section(manuscript_id: str, new: NewSection, manuscripts: Manuscripts) -> ManuscriptAnswer:
    """Add a section to a manuscript."""
    return ManuscriptAnswer.of(manuscripts.add_section(manuscript_id, new))


@router.patch("/manuscripts/{manuscript_id}/sections/{section_id}")
def change_section(
    manuscript_id: str, section_id: str, changes: SectionChanges, manuscripts: Manuscripts
) -> ManuscriptAnswer:
    """Change a section."""
    return ManuscriptAnswer.of(manuscripts.change_section(manuscript_id, section_id, changes))


@router.delete("/manuscripts/{manuscript_id}/sections/{section_id}")
def delete_section(
    manuscript_id: str, section_id: str, manuscripts: Manuscripts
) -> ManuscriptAnswer:
    """Remove a section from a manuscript."""
    return ManuscriptAnswer.of(manuscripts.delete_section(manuscript_id, section_id))


@router.post("/manuscripts/{manuscript_id}/authors", status_code=201)
def add_author(manuscript_id: str, new: NewAuthor, manuscripts: Manuscripts) -> ManuscriptAnswer:
    """Add an author to a manuscript."""
    return ManuscriptAnswer.of(manuscripts.add_author(manuscript_id, new))


@router.patch("/manuscripts/{manuscript_id}/authors/{author_id}")
def change_author(
    manuscript_id: str, author_id: str, changes: AuthorChanges, manuscripts: Manuscripts
) -> ManuscriptAnswer:
    """Change an author."""
    return ManuscriptAnswer.of(manuscripts.change_author(manuscript_id, author_id, changes))


@router.delete("/manuscripts/{manuscript_id}/authors/{author_id}")
def delete_author(manuscript_id: str, author_id: str, manuscripts: Manuscripts) -> ManuscriptAnswer:
    """Remove an author from a manuscript."""
    return ManuscriptAnswer.of(manuscripts.delete_author(manuscript_id, author_id))
