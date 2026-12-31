"""Papers saved inside a project and notes written about them."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class ProjectPaper:
    """A paper added to a project from an external source such as OpenAlex."""

    id: str
    project_id: str
    title: str | None
    authors: tuple[str, ...]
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
    retracted: bool = False
    """Whether OpenAlex marked the paper retracted when it was added."""
    suggested_by: str | None = None
    """The agent that suggested it. The person who accepted it added it."""


@dataclass(frozen=True, slots=True)
class PaperNote:
    """A note written by a person about a project paper."""

    id: str
    project_id: str
    paper_id: str
    text: str
    page: str | None
    made_by: str
    made_at: datetime
    version: int
