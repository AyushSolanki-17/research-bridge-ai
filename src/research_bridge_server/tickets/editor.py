"""Opens and saves one ticket. The ticket services share it."""

from dataclasses import dataclass, replace
from datetime import datetime

from research_bridge_server.change_history.models import ChangeKind, FieldChange
from research_bridge_server.change_history.service import ChangeHistory
from research_bridge_server.core.identity import Person
from research_bridge_server.projects.models import Project
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.sprints.service import SprintService
from research_bridge_server.tickets.exceptions import TicketNotFound
from research_bridge_server.tickets.graph import TicketGraph
from research_bridge_server.tickets.models import Side, Ticket
from research_bridge_server.tickets.repository import TicketRepository


@dataclass(frozen=True, slots=True)
class TicketInProject:
    """A ticket with the graph that knows the tickets around it."""

    ticket: Ticket
    graph: TicketGraph


@dataclass(frozen=True, slots=True)
class TicketEditor:
    """Every change locks the project first.

    So changes to one project happen one after the other, and numbers, places and circles are
    always checked against the newest tickets.
    """

    tickets: TicketRepository
    projects: ProjectService
    sprints: SprintService
    history: ChangeHistory
    person: Person
    now: datetime

    def project_of(self, ticket_id: str) -> str:
        """Return the ID of the ticket's project. Raises TicketNotFound."""
        project_id = self.tickets.project_of(ticket_id)
        if project_id is None:
            raise TicketNotFound("There is no such ticket. It may be in another organization.")
        return project_id

    def graph_of(self, project: Project) -> TicketGraph:
        """Read every ticket and sprint of a project."""
        return TicketGraph(
            project, self.tickets.list_all(project.id), self.sprints.list_in(project)
        )

    def show(self, ticket_id: str, project: Project) -> TicketInProject:
        """Return the ticket as it is now. Raises PartTurnedOff if it is hidden."""
        graph = self.graph_of(project)
        ticket = graph.all[ticket_id]
        require_side(project, ticket.side)
        return TicketInProject(ticket, graph)

    def find(self, ticket_id: str) -> TicketInProject:
        """Return one ticket. Raises TicketNotFound, or PartTurnedOff if it is hidden."""
        return self.show(ticket_id, self.projects.find(self.project_of(ticket_id)))

    def lock(self, ticket_id: str, version: int) -> tuple[Project, TicketGraph, Ticket]:
        """Return the newest records, after checking that the person saw this version."""
        project = self.projects.lock(self.project_of(ticket_id))
        found = self.show(ticket_id, project)
        found.ticket.require_version(version)
        return project, found.graph, found.ticket

    def add(self, ticket: Ticket) -> None:
        """Save a new ticket."""
        self.tickets.add(ticket, created_by=self.person.id, created_at=self.now)
        self.history.record_ticket(ticket.project_id, ticket.id, ChangeKind.CREATED, "Created")

    def save(
        self, ticket: Ticket, kind: ChangeKind, text: str, changes: tuple[FieldChange, ...] = ()
    ) -> None:
        """Save a changed ticket and remember what was done."""
        self.tickets.save(replace(ticket, version=ticket.version + 1))
        self.history.record_ticket(ticket.project_id, ticket.id, kind, text, changes)


def require_side(project: Project, side: Side) -> None:
    """Raise PartTurnedOff if the project does not use this side."""
    if side.part:
        project.require_part(side.part)
