"""The web addresses of manuscripts, sections and authors."""

from datetime import date

from fastapi import APIRouter
from pydantic import BaseModel

from research_bridge_server.manuscripts.dependencies import Authors, Manuscripts, Sections
from research_bridge_server.manuscripts.models import Manuscript, ManuscriptState, SectionState
from research_bridge_server.manuscripts.schemas import (
    AuthorChanges,
    ManuscriptChanges,
    NewAuthor,
    NewManuscript,
    NewSection,
    SectionChanges,
)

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
def add_section(manuscript_id: str, new: NewSection, sections: Sections) -> ManuscriptAnswer:
    """Add a section to a manuscript."""
    return ManuscriptAnswer.of(sections.add(manuscript_id, new))


@router.patch("/manuscripts/{manuscript_id}/sections/{section_id}")
def change_section(
    manuscript_id: str, section_id: str, changes: SectionChanges, sections: Sections
) -> ManuscriptAnswer:
    """Change a section."""
    return ManuscriptAnswer.of(sections.change(manuscript_id, section_id, changes))


@router.delete("/manuscripts/{manuscript_id}/sections/{section_id}")
def delete_section(manuscript_id: str, section_id: str, sections: Sections) -> ManuscriptAnswer:
    """Remove a section from a manuscript."""
    return ManuscriptAnswer.of(sections.delete(manuscript_id, section_id))


@router.post("/manuscripts/{manuscript_id}/authors", status_code=201)
def add_author(manuscript_id: str, new: NewAuthor, authors: Authors) -> ManuscriptAnswer:
    """Add an author to a manuscript."""
    return ManuscriptAnswer.of(authors.add(manuscript_id, new))


@router.patch("/manuscripts/{manuscript_id}/authors/{author_id}")
def change_author(
    manuscript_id: str, author_id: str, changes: AuthorChanges, authors: Authors
) -> ManuscriptAnswer:
    """Change an author."""
    return ManuscriptAnswer.of(authors.change(manuscript_id, author_id, changes))


@router.delete("/manuscripts/{manuscript_id}/authors/{author_id}")
def delete_author(manuscript_id: str, author_id: str, authors: Authors) -> ManuscriptAnswer:
    """Remove an author from a manuscript."""
    return ManuscriptAnswer.of(authors.delete(manuscript_id, author_id))
