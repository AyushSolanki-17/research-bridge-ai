"""The web addresses of tickets."""

from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from research_bridge_server.accounts.store import AccountsStore
from research_bridge_server.dependencies import CurrentPerson, CurrentTime, RequestTransaction
from research_bridge_server.projects.routes import Projects
from research_bridge_server.tickets.board import Board
from research_bridge_server.tickets.history import HistoryLine
from research_bridge_server.tickets.inputs import Move, NewBlock, NewTicket, TicketChanges
from research_bridge_server.tickets.models import Block, Priority, Side, Ticket, TicketState
from research_bridge_server.tickets.service import TicketFilter, TicketOnBoard, TicketService
from research_bridge_server.tickets.sprints import Sprint

router = APIRouter(prefix="/api", tags=["tickets"])


class TicketLink(BaseModel):
    """Another ticket, with enough to show and open it."""

    id: str
    key: str
    title: str
    state: TicketState


class SprintLink(BaseModel):
    """The sprint of a ticket."""

    id: str
    title: str


class TicketAnswer(BaseModel):
    """A ticket as the board shows it."""

    id: str
    project_id: str
    key: str
    title: str
    description: str
    side: Side
    checks: list[str]
    state: TicketState
    state_since: datetime
    priority: Priority
    reason: str
    needs: list[TicketLink]
    parent: TicketLink | None
    subtasks: list[TicketLink]
    sprint: SprintLink | None
    epic_id: str | None
    block: Block | None
    can_start: bool
    version: int


class TicketWithHistory(TicketAnswer):
    """One ticket with everything that happened to it, newest first."""

    history: list[HistoryLine]


def ticket_service(
    transaction: RequestTransaction, person: CurrentPerson, now: CurrentTime, projects: Projects
) -> TicketService:
    """Give a route, or another area, the service for this request."""
    return TicketService(transaction, person, now, projects)


type Tickets = Annotated[TicketService, Depends(ticket_service)]


def move_event(
    request: Request, transaction: RequestTransaction, person: CurrentPerson, now: CurrentTime
) -> Callable[[str], None]:
    """Event: tell the areas that follow a person's move, without depending on them."""

    def announce(ticket_id: str) -> None:
        for follow in request.app.state.after_ticket_move:
            follow(transaction, person, now, ticket_id)

    return announce


type Moved = Annotated[Callable[[str], None], Depends(move_event)]


@router.get("/projects/{project_id}/tickets")
def list_tickets(
    project_id: str, wanted: Annotated[TicketFilter, Depends()], tickets: Tickets
) -> list[TicketAnswer]:
    """The tickets that fit the filter, in the order of their columns."""
    return [_answer(found) for found in tickets.find_all(project_id, wanted)]


@router.post("/projects/{project_id}/tickets", status_code=201)
def create_ticket(project_id: str, new: NewTicket, tickets: Tickets) -> TicketAnswer:
    """Add a ticket at the end of To do."""
    return _answer(tickets.create(project_id, new))


@router.get("/tickets/{ticket_id}")
def show_ticket(
    ticket_id: str,
    tickets: Tickets,
    person: CurrentPerson,
    transaction: RequestTransaction,
) -> TicketWithHistory:
    """One ticket with its history."""
    answer = _answer(tickets.find(ticket_id))
    history: Sequence[HistoryLine] = tickets.history_of(ticket_id)
    names = AccountsStore(transaction).names_by_ids(
        person.organization_id, [line.person_id for line in history]
    )
    named_history = [
        replace(line, person_name=names.get(line.person_id, "You")) for line in history
    ]
    return TicketWithHistory(**dict(answer), history=named_history)


@router.patch("/tickets/{ticket_id}")
def change_ticket(ticket_id: str, changes: TicketChanges, tickets: Tickets) -> TicketAnswer:
    """Change only the fields that are sent."""
    return _answer(tickets.change(ticket_id, changes))


@router.post("/tickets/{ticket_id}/move")
def move_ticket(ticket_id: str, move: Move, tickets: Tickets, moved_event: Moved) -> TicketAnswer:
    """Move a ticket one step, or to another place in its column."""
    moved = tickets.move(ticket_id, move)
    moved_event(ticket_id)
    return _answer(moved)


@router.post("/tickets/{ticket_id}/block")
def block_ticket(ticket_id: str, block: NewBlock, tickets: Tickets) -> TicketAnswer:
    """Say why a ticket cannot go on."""
    return _answer(tickets.block(ticket_id, block))


@router.delete("/tickets/{ticket_id}/block")
def unblock_ticket(ticket_id: str, version: int, tickets: Tickets) -> TicketAnswer:
    """Let a ticket go on. The version is in the address: `?version=3`."""
    return _answer(tickets.unblock(ticket_id, version))


def _answer(found: TicketOnBoard) -> TicketAnswer:
    ticket, board = found.ticket, found.board
    parent = board.parent_of(ticket)
    return TicketAnswer(
        id=ticket.id,
        project_id=ticket.project_id,
        key=board.key(ticket),
        title=ticket.title,
        description=ticket.description,
        side=ticket.side,
        checks=list(ticket.checks),
        state=ticket.state,
        state_since=ticket.state_since,
        priority=ticket.priority,
        reason=ticket.reason,
        needs=[_link(need, board) for need in board.needs_of(ticket)],
        parent=_link(parent, board) if parent else None,
        subtasks=[_link(subtask, board) for subtask in board.subtasks_of(ticket)],
        sprint=_sprint_link(board.sprint_of(ticket)),
        epic_id=ticket.epic_id,
        block=ticket.block,
        can_start=board.can_start(ticket),
        version=ticket.version,
    )


def _link(ticket: Ticket, board: Board) -> TicketLink:
    return TicketLink(id=ticket.id, key=board.key(ticket), title=ticket.title, state=ticket.state)


def _sprint_link(sprint: Sprint | None) -> SprintLink | None:
    return SprintLink(id=sprint.id, title=sprint.title) if sprint else None
