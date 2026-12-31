"""What a person can do with comments. Find the ticket first: this does not check it."""

from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.comments.models import MAX_COMMENT_LENGTH, TicketComment
from research_bridge_server.comments.repository import CommentRepository
from research_bridge_server.core.exceptions import InvalidInputError
from research_bridge_server.core.identity import Person


class CommentService:
    """Comments of the person's organization, inside one transaction."""

    def __init__(self, connection: Connection, person: Person, now: datetime) -> None:
        self._comments = CommentRepository(connection, person.organization_id)
        self._person = person
        self._now = now

    def add(
        self, project_id: str, ticket_id: str, text: str, kind: str = "comment"
    ) -> TicketComment:
        """Save a comment by this person and return it. Raises InvalidInputError."""
        cleaned = text.strip()
        if not cleaned:
            raise InvalidInputError("Comment must not be empty.")
        if len(cleaned) > MAX_COMMENT_LENGTH:
            raise InvalidInputError(f"Comment must be at most {MAX_COMMENT_LENGTH} characters.")
        comment = TicketComment(
            id=str(uuid4()),
            project_id=project_id,
            ticket_id=ticket_id,
            author_id=self._person.id,
            text=cleaned,
            kind=kind,
            created_at=self._now,
        )
        self._comments.add(comment)
        return comment

    def list_for_ticket(self, ticket_id: str) -> list[TicketComment]:
        """Return comments for one ticket, newest first."""
        return self._comments.list_for_ticket(ticket_id)
