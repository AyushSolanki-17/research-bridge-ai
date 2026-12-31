"""Manuscripts, sections, authors and readiness checks."""

from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class ManuscriptState(StrEnum):
    """Where a manuscript stands."""

    WRITING = "writing"
    SENT = "sent"
    ACCEPTED = "accepted"
    REJECTED = "rejected"


class SectionState(StrEnum):
    """Where a section stands."""

    NOT_STARTED = "not_started"
    DRAFT = "draft"
    READY = "ready"


@dataclass(frozen=True, slots=True)
class ManuscriptSection:
    """One section of a paper plan and the claims placed in it."""

    id: str
    name: str
    order: int
    state: SectionState
    claims: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ManuscriptAuthor:
    """One author listed on a manuscript. Never log names."""

    id: str
    name: str
    order: int
    role: str


@dataclass(frozen=True, slots=True)
class CheckCount:
    """One readiness check count."""

    reason: str
    count: int


@dataclass(frozen=True, slots=True)
class Manuscript:
    """A paper plan with sections, authors, milestone deadline and checks."""

    id: str
    project_id: str
    title: str
    venue: str
    state: ManuscriptState
    sections: tuple[ManuscriptSection, ...]
    authors: tuple[ManuscriptAuthor, ...]
    deadline: date | None
    to_check: tuple[CheckCount, ...]
    version: int
