"""A comment on a ticket."""

from dataclasses import dataclass
from datetime import datetime

MAX_COMMENT_LENGTH = 10_000


@dataclass(frozen=True, slots=True)
class TicketComment:
    """One comment or review note on a ticket."""

    id: str
    project_id: str
    ticket_id: str
    author_id: str
    text: str
    kind: str
    created_at: datetime
