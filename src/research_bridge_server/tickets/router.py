"""The web addresses of tickets."""

from collections.abc import Sequence
from dataclasses import replace
from typing import Annotated

from fastapi import APIRouter, Depends

from research_bridge_server.change_history.models import HistoryLine
from research_bridge_server.core.dependencies import CurrentPerson
from research_bridge_server.people.dependencies import People
from research_bridge_server.tickets.dependencies import Moved, TicketProgress, Tickets
from research_bridge_server.tickets.schemas import (
    BlockTicketRequest,
    CreateTicketRequest,
    MoveTicketRequest,
    TicketResponse,
    TicketWithHistoryRequest,
    UpdateTicketRequest,
)
from research_bridge_server.tickets.service import TicketFilter

router = APIRouter(prefix="/api", tags=["tickets"])


@router.get("/projects/{project_id}/tickets")
def list_tickets(
    project_id: str, wanted: Annotated[TicketFilter, Depends()], tickets: Tickets
) -> list[TicketResponse]:
    """The tickets that fit the filter, in the order of their columns."""
    return [TicketResponse.of(found) for found in tickets.find_all(project_id, wanted)]


@router.post("/projects/{project_id}/tickets", status_code=201)
def create_ticket(project_id: str, new: CreateTicketRequest, tickets: Tickets) -> TicketResponse:
    """Add a ticket at the end of To do."""
    return TicketResponse.of(tickets.create(project_id, new))


@router.get("/tickets/{ticket_id}")
def show_ticket(
    ticket_id: str,
    tickets: Tickets,
    person: CurrentPerson,
    people: People,
) -> TicketWithHistoryRequest:
    """One ticket with its history."""
    answer = TicketResponse.of(tickets.find(ticket_id))
    history: Sequence[HistoryLine] = tickets.history_of(ticket_id)
    names = people.names_of(person, {line.person_id for line in history})
    named_history = [
        replace(line, person_name=names.get(line.person_id, "You")) for line in history
    ]
    return TicketWithHistoryRequest(**dict(answer), history=named_history)


@router.patch("/tickets/{ticket_id}")
def change_ticket(ticket_id: str, changes: UpdateTicketRequest, tickets: Tickets) -> TicketResponse:
    """Change only the fields that are sent."""
    return TicketResponse.of(tickets.change(ticket_id, changes))


@router.post("/tickets/{ticket_id}/move")
def move_ticket(
    ticket_id: str, move: MoveTicketRequest, tickets: TicketProgress, moved_event: Moved
) -> TicketResponse:
    """Move a ticket one step, or to another place in its column."""
    moved = tickets.move(ticket_id, move)
    moved_event(ticket_id)
    return TicketResponse.of(moved)


@router.post("/tickets/{ticket_id}/block")
def block_ticket(
    ticket_id: str, block: BlockTicketRequest, tickets: TicketProgress
) -> TicketResponse:
    """Say why a ticket cannot go on."""
    return TicketResponse.of(tickets.block(ticket_id, block))


@router.delete("/tickets/{ticket_id}/block")
def unblock_ticket(ticket_id: str, version: int, tickets: TicketProgress) -> TicketResponse:
    """Let a ticket go on. The version is in the address: `?version=3`."""
    return TicketResponse.of(tickets.unblock(ticket_id, version))
