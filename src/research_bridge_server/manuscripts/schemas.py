"""What a person or program sends to manage paper plans."""

from datetime import date
from typing import NotRequired, TypedDict

from pydantic import with_config

from research_bridge_server.core.schemas import STRICT, Name, OptionalText
from research_bridge_server.manuscripts.models import ManuscriptState, SectionState


@with_config(STRICT)
class NewManuscript(TypedDict):
    """A new paper plan."""

    title: Name
    venue: NotRequired[OptionalText]
    deadline: NotRequired[date | None]


@with_config(STRICT)
class ManuscriptChanges(TypedDict, total=False):
    """Only the fields to change on a manuscript, with its current version."""

    title: Name
    venue: OptionalText
    state: ManuscriptState
    deadline: date | None
    version: int


@with_config(STRICT)
class NewSection(TypedDict):
    """A new section on a manuscript."""

    name: Name
    order: NotRequired[int]
    state: NotRequired[SectionState]
    claims: NotRequired[list[str]]


@with_config(STRICT)
class SectionChanges(TypedDict, total=False):
    """Only the fields to change on a section."""

    name: Name
    order: int
    state: SectionState
    claims: list[str]


@with_config(STRICT)
class NewAuthor(TypedDict):
    """A new author on a manuscript."""

    name: Name
    order: NotRequired[int]
    role: NotRequired[OptionalText]


@with_config(STRICT)
class AuthorChanges(TypedDict, total=False):
    """Only the fields to change on an author."""

    name: Name
    order: int
    role: OptionalText
