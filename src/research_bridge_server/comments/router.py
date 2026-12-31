"""The web addresses of comments on a ticket."""

from fastapi import APIRouter, status

from research_bridge_server.comments.dependencies import Comments
from research_bridge_server.comments.schemas import AddCommentRequest, CommentResponse
from research_bridge_server.tickets.dependencies import Tickets

router = APIRouter(prefix="/api/tickets/{ticket_id}/comments", tags=["comments"])


@router.get("")
def list_comments(ticket_id: str, tickets: Tickets, comments: Comments) -> list[CommentResponse]:
    """List comments on a ticket, newest first."""
    tickets.find(ticket_id)
    return [CommentResponse.from_model(item) for item in comments.list_for_ticket(ticket_id)]


@router.post("", status_code=status.HTTP_201_CREATED)
def add_comment(
    ticket_id: str, body: AddCommentRequest, tickets: Tickets, comments: Comments
) -> CommentResponse:
    """Add a person's comment to a ticket."""
    ticket = tickets.find(ticket_id).ticket
    return CommentResponse.from_model(comments.add(ticket.project_id, ticket.id, body.text))
