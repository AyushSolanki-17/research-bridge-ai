"""What a person or program sends to add or change project papers and notes."""

from typing import NotRequired, TypedDict

from pydantic import with_config

from research_bridge_server.core.schemas import STRICT, Name, RequiredText


@with_config(STRICT)
class NewProjectPaper(TypedDict):
    """A paper to add to a project by DOI."""

    doi: RequiredText
    question_id: NotRequired[RequiredText | None]


@with_config(STRICT)
class ProjectPaperChanges(TypedDict, total=False):
    """Only the fields to change on a project paper."""

    question_id: RequiredText | None
    version: int


@with_config(STRICT)
class NewNote(TypedDict):
    """A new note on a project paper."""

    text: RequiredText
    page: NotRequired[Name | None]


@with_config(STRICT)
class NoteChanges(TypedDict, total=False):
    """Only the fields to change on a note."""

    text: RequiredText
    page: Name | None
    version: int
