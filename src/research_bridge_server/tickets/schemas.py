"""Requests and responses of tickets."""

from datetime import datetime
from typing import Annotated, NotRequired, Required, TypedDict

from pydantic import BaseModel, Field, StringConstraints, with_config

from research_bridge_server.change_history.models import HistoryLine
from research_bridge_server.core.schemas import STRICT, Name, OptionalText, RequiredText
from research_bridge_server.sprints.models import Sprint
from research_bridge_server.tickets.editor import TicketInProject
from research_bridge_server.tickets.graph import TicketGraph
from research_bridge_server.tickets.models import Block, Priority, Side, Ticket, TicketState

_DESCRIPTION_LENGTH = 20_000
_MOST_CHECKS = 50
_MOST_NEEDS = 100

type Description = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=_DESCRIPTION_LENGTH)
]
type Checks = Annotated[list[Name], Field(max_length=_MOST_CHECKS)]
"""How a person sees that the work is finished."""
type Needs = Annotated[list[str], Field(max_length=_MOST_NEEDS)]
"""IDs of tickets."""


@with_config(STRICT)
class CreateTicketRequest(TypedDict):
    """Only a title and a side are needed to write an idea down."""

    title: Name
    side: Side
    description: NotRequired[Description]
    checks: NotRequired[Checks]
    priority: NotRequired[Priority]
    reason: NotRequired[OptionalText]
    needs: NotRequired[Needs]
    parent_id: NotRequired[str | None]
    sprint_id: NotRequired[str | None]


@with_config(STRICT)
class UpdateTicketRequest(TypedDict, total=False):
    """The version that the person saw, and only the fields to change."""

    version: Required[int]
    title: Name
    side: Side
    description: Description
    checks: Checks
    priority: Priority
    reason: OptionalText
    needs: Needs
    parent_id: str | None
    sprint_id: str | None
    epic_id: str | None


@with_config(STRICT)
class MoveTicketRequest(TypedDict):
    """Where a ticket goes. The same state only changes its place in the column."""

    to: TicketState
    version: int
    before: NotRequired[str | None]
    """The ID of the ticket that comes after it. Without one, it goes to the end."""


@with_config(STRICT)
class BlockTicketRequest(TypedDict):
    """Why a ticket cannot go on."""

    note: RequiredText
    version: int


class TicketLinkRequest(BaseModel):
    """Another ticket, with enough to show and open it."""

    id: str
    key: str
    title: str
    state: TicketState


class SprintLinkRequest(BaseModel):
    """The sprint of a ticket."""

    id: str
    title: str


class TicketResponse(BaseModel):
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
    needs: list[TicketLinkRequest]
    parent: TicketLinkRequest | None
    subtasks: list[TicketLinkRequest]
    sprint: SprintLinkRequest | None
    epic_id: str | None
    block: Block | None
    can_start: bool
    version: int

    @classmethod
    def of(cls, found: TicketInProject) -> "TicketResponse":
        """Build the answer."""
        ticket, graph = found.ticket, found.graph
        parent = graph.parent_of(ticket)
        return cls(
            id=ticket.id,
            project_id=ticket.project_id,
            key=graph.key(ticket),
            title=ticket.title,
            description=ticket.description,
            side=ticket.side,
            checks=list(ticket.checks),
            state=ticket.state,
            state_since=ticket.state_since,
            priority=ticket.priority,
            reason=ticket.reason,
            needs=[_link(need, graph) for need in graph.needs_of(ticket)],
            parent=_link(parent, graph) if parent else None,
            subtasks=[_link(subtask, graph) for subtask in graph.subtasks_of(ticket)],
            sprint=_sprint_link(graph.sprint_of(ticket)),
            epic_id=ticket.epic_id,
            block=ticket.block,
            can_start=graph.can_start(ticket),
            version=ticket.version,
        )


class TicketWithHistoryRequest(TicketResponse):
    """One ticket with everything that happened to it, newest first."""

    history: list[HistoryLine]


def _link(ticket: Ticket, graph: TicketGraph) -> TicketLinkRequest:
    return TicketLinkRequest(
        id=ticket.id, key=graph.key(ticket), title=ticket.title, state=ticket.state
    )


def _sprint_link(sprint: Sprint | None) -> SprintLinkRequest | None:
    return SprintLinkRequest(id=sprint.id, title=sprint.title) if sprint else None
