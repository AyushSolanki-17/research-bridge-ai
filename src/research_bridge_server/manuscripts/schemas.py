"""Requests and responses of manuscripts."""

from datetime import date
from typing import NotRequired, TypedDict

from pydantic import BaseModel, with_config

from research_bridge_server.core.schemas import STRICT, Name, OptionalText
from research_bridge_server.manuscripts.models import Manuscript, ManuscriptState, SectionState


@with_config(STRICT)
class CreateManuscriptRequest(TypedDict):
    """A new paper plan."""

    title: Name
    venue: NotRequired[OptionalText]
    deadline: NotRequired[date | None]


@with_config(STRICT)
class UpdateManuscriptRequest(TypedDict, total=False):
    """Only the fields to change on a manuscript, with its current version."""

    title: Name
    venue: OptionalText
    state: ManuscriptState
    deadline: date | None
    version: int


@with_config(STRICT)
class CreateSectionRequest(TypedDict):
    """A new section on a manuscript."""

    name: Name
    order: NotRequired[int]
    state: NotRequired[SectionState]
    claims: NotRequired[list[str]]


@with_config(STRICT)
class UpdateSectionRequest(TypedDict, total=False):
    """Only the fields to change on a section."""

    name: Name
    order: int
    state: SectionState
    claims: list[str]


@with_config(STRICT)
class CreateAuthorRequest(TypedDict):
    """A new author on a manuscript."""

    name: Name
    order: NotRequired[int]
    role: NotRequired[OptionalText]


@with_config(STRICT)
class UpdateAuthorRequest(TypedDict, total=False):
    """Only the fields to change on an author."""

    name: Name
    order: int
    role: OptionalText


class SectionResponse(BaseModel):
    """One section as a caller gets it."""

    id: str
    name: str
    order: int
    state: SectionState
    claims: list[str]


class AuthorResponse(BaseModel):
    """One author as a caller gets it."""

    id: str
    name: str
    order: int
    role: str


class CheckCountResponse(BaseModel):
    """One readiness check count."""

    reason: str
    count: int


class ManuscriptResponse(BaseModel):
    """A manuscript as a caller gets it."""

    id: str
    title: str
    venue: str
    state: ManuscriptState
    sections: list[SectionResponse]
    authors: list[AuthorResponse]
    deadline: date | None
    to_check: list[CheckCountResponse]
    version: int

    @classmethod
    def of(cls, manuscript: Manuscript) -> "ManuscriptResponse":
        """Build the answer for a manuscript."""
        return cls(
            id=manuscript.id,
            title=manuscript.title,
            venue=manuscript.venue,
            state=manuscript.state,
            sections=[
                SectionResponse(
                    id=s.id,
                    name=s.name,
                    order=s.order,
                    state=s.state,
                    claims=list(s.claims),
                )
                for s in manuscript.sections
            ],
            authors=[
                AuthorResponse(id=a.id, name=a.name, order=a.order, role=a.role)
                for a in manuscript.authors
            ],
            deadline=manuscript.deadline,
            to_check=[
                CheckCountResponse(reason=c.reason, count=c.count) for c in manuscript.to_check
            ],
            version=manuscript.version,
        )
