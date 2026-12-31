"""The web addresses of comments on a ticket."""

from typing import Annotated

from fastapi import APIRouter, Depends, status

from research_bridge_server.comments.schemas import AddCommentBody, CommentAnswer
from research_bridge_server.comments.service import CommentService
from research_bridge_server.core.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.tickets.dependencies import Tickets

router = APIRouter(prefix="/api/tickets/{ticket_id}/comments", tags=["comments"])


def _comments(
    transaction: RequestTransaction, person: CurrentPerson, now: CurrentTime
) -> CommentService:
    return CommentService(transaction, person, now)


type Comments = Annotated[CommentService, Depends(_comments)]


@router.get("")
def list_comments(ticket_id: str, tickets: Tickets, comments: Comments) -> list[CommentAnswer]:
    """List comments on a ticket, newest first."""
    tickets.find(ticket_id)
    return [CommentAnswer.from_model(item) for item in comments.list_for_ticket(ticket_id)]


@router.post("", status_code=status.HTTP_201_CREATED)
def add_comment(
    ticket_id: str, body: AddCommentBody, tickets: Tickets, comments: Comments
) -> CommentAnswer:
    """Add a person's comment to a ticket."""
    ticket = tickets.find(ticket_id).ticket
    return CommentAnswer.from_model(comments.add(ticket.project_id, ticket.id, body.text))
