"""What the server answers about tickets."""

from datetime import datetime

from pydantic import BaseModel

from research_bridge_server.change_history.models import HistoryLine
from research_bridge_server.sprints.models import Sprint
from research_bridge_server.tickets.editor import TicketInProject
from research_bridge_server.tickets.graph import TicketGraph
from research_bridge_server.tickets.models import Block, Priority, Side, Ticket, TicketState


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

    @classmethod
    def of(cls, found: TicketInProject) -> "TicketAnswer":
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


class TicketWithHistory(TicketAnswer):
    """One ticket with everything that happened to it, newest first."""

    history: list[HistoryLine]


def _link(ticket: Ticket, graph: TicketGraph) -> TicketLink:
    return TicketLink(id=ticket.id, key=graph.key(ticket), title=ticket.title, state=ticket.state)


def _sprint_link(sprint: Sprint | None) -> SprintLink | None:
    return SprintLink(id=sprint.id, title=sprint.title) if sprint else None
