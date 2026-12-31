"""Requests and responses of comments."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from research_bridge_server.comments.models import MAX_COMMENT_LENGTH, TicketComment


class AddCommentRequest(BaseModel):
    """Input to add a comment to a ticket."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=MAX_COMMENT_LENGTH)


class CommentResponse(BaseModel):
    """One comment on a ticket."""

    id: str
    ticket_id: str
    author_id: str
    text: str
    kind: str
    created_at: datetime

    @classmethod
    def from_model(cls, item: TicketComment) -> "CommentResponse":
        """Build from a domain model."""
        return cls(
            id=item.id,
            ticket_id=item.ticket_id,
            author_id=item.author_id,
            text=item.text,
            kind=item.kind,
            created_at=item.created_at,
        )
