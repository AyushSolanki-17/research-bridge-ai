"""What a person can do with tickets. Web routes and other areas call this."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from uuid import uuid4

from research_bridge_server.change_history.models import (
    ChangeKind,
    HistoryLine,
    RecentChange,
    Value,
    compare,
)
from research_bridge_server.change_history.service import ChangeHistory
from research_bridge_server.projects.models import Project
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.tickets.editor import TicketEditor, TicketInProject, require_side
from research_bridge_server.tickets.exceptions import EpicsOff, LinkInvalid
from research_bridge_server.tickets.graph import TicketGraph, end_of, is_shown
from research_bridge_server.tickets.link_rules import require_valid_links
from research_bridge_server.tickets.models import Priority, Side, Ticket, TicketNotice, TicketState
from research_bridge_server.tickets.repository import TicketRepository
from research_bridge_server.tickets.schemas import CreateTicketRequest, UpdateTicketRequest


@dataclass(frozen=True, slots=True)
class TicketFilter:
    """Which tickets to list. None means all."""

    side: Side | None = None
    state: TicketState | None = None
    sprint: str | None = None
    can_start: bool | None = None

    def fits(self, ticket: Ticket, graph: TicketGraph) -> bool:
        """Whether the ticket has everything that was asked for."""
        wanted_and_found = (
            (self.side, ticket.side),
            (self.state, ticket.state),
            (self.sprint, ticket.sprint_id),
            (self.can_start, graph.can_start(ticket)),
        )
        return all(wanted is None or wanted == found for wanted, found in wanted_and_found)


class TicketService:
    """Tickets of the person's organization, inside one transaction.

    Every change locks the project first. So changes to one project happen one after the other,
    and numbers, places and circles are always checked against the newest tickets.
    """

    def __init__(
        self,
        tickets: TicketRepository,
        editor: TicketEditor,
        history: ChangeHistory,
        projects: ProjectService,
    ) -> None:
        self._tickets = tickets
        self._editor = editor
        self._history = history
        self._projects = projects

    def find_all(self, project_id: str, wanted: TicketFilter) -> Sequence[TicketInProject]:
        """Return the shown tickets that fit, in the order of their columns.

        Raises ProjectNotFound.
        """
        graph = self._editor.graph_of(self._projects.find(project_id))
        return [TicketInProject(entry, graph) for entry in graph.shown if wanted.fits(entry, graph)]

    def find(self, ticket_id: str) -> TicketInProject:
        """Return one ticket. Raises TicketNotFound, or PartTurnedOff if it is hidden."""
        return self._editor.find(ticket_id)

    def list_notices(self) -> Sequence[TicketNotice]:
        """Return the shown tickets of every project that are in Review or blocked."""
        projects = {project.id: project for project in self._projects.list_all()}
        return [
            notice
            for notice in self._tickets.list_notices()
            if notice.project_id in projects and is_shown(notice.side, projects[notice.project_id])
        ]

    def list_recent_changes(self, limit: int) -> Sequence[RecentChange]:
        """Return the newest changes to shown tickets of every project, newest first."""
        projects = self._projects.list_all()
        hidden = [
            (project.id, side)
            for project in projects
            for side in Side
            if not is_shown(side, project)
        ]
        return self._history.list_recent([project.id for project in projects], hidden, limit)

    def history_of(self, ticket_id: str) -> Sequence[HistoryLine]:
        """Return what happened to a ticket, newest first. Find the ticket first."""
        return self._history.of_ticket(ticket_id)

    def create(self, project_id: str, new: CreateTicketRequest) -> TicketInProject:
        """Add a ticket at the end of To do.

        Raises ProjectNotFound, PartTurnedOff, LinkInvalid, SubtaskRefused or CircleRefused.
        """
        project = self._projects.lock(project_id)
        require_side(project, new["side"])
        graph = self._editor.graph_of(project)
        ticket = Ticket(
            id=str(uuid4()),
            project_id=project_id,
            number=self._tickets.next_number(project_id),
            title=new["title"],
            description=new.get("description", ""),
            side=new["side"],
            checks=tuple(new.get("checks", ())),
            priority=new.get("priority", Priority.NORMAL),
            reason=new.get("reason", ""),
            needs=_without_repeats(new.get("needs", ())),
            parent_id=new.get("parent_id"),
            sprint_id=new.get("sprint_id"),
            position=end_of(graph, TicketState.TODO),
            state_since=self._editor.now,
        )
        require_valid_links(graph, ticket)
        if ticket.sprint_id is not None:
            self._editor.sprints.register_ticket_in_sprint(project_id, ticket.sprint_id, ticket.id)
        self._editor.add(ticket)
        return self._editor.show(ticket.id, project)

    def change(self, ticket_id: str, changes: UpdateTicketRequest) -> TicketInProject:
        """Change the fields that are sent.

        Raises TicketNotFound, TicketChangedMeanwhile, PartTurnedOff, ChecksMissing, LinkInvalid,
        SubtaskRefused or CircleRefused.
        """
        project, graph, ticket = self._editor.lock(ticket_id, changes["version"])
        require_side(project, changes.get("side", ticket.side))
        epics = self._epic_titles(project, ticket, changes)
        changed = replace(
            ticket,
            title=changes.get("title", ticket.title),
            description=changes.get("description", ticket.description),
            side=changes.get("side", ticket.side),
            checks=tuple(changes.get("checks", ticket.checks)),
            priority=changes.get("priority", ticket.priority),
            reason=changes.get("reason", ticket.reason),
            needs=_changed_needs(changes, ticket, graph),
            parent_id=_changed_parent(changes, ticket, graph),
            sprint_id=changes.get("sprint_id", ticket.sprint_id),
            epic_id=changes.get("epic_id", ticket.epic_id),
        )
        require_valid_links(graph, changed)
        if changed.sprint_id is not None and changed.sprint_id != ticket.sprint_id:
            self._editor.sprints.register_ticket_in_sprint(
                project.id, changed.sprint_id, changed.id
            )

        after = TicketGraph(project, [*graph.shown, changed], graph.sprints.values())
        fields = compare(_readable(ticket, graph, epics), _readable(changed, after, epics))
        if fields:
            names = ", ".join(change.field for change in fields)
            self._editor.save(changed, ChangeKind.CHANGED, f"Changed {names}", fields)
        return self._editor.show(ticket_id, project)

    def has_sprint(self, project_id: str, sprint_id: str) -> bool:
        """Whether the sprint belongs to the project. Raises ProjectNotFound."""
        return self._editor.graph_of(self._projects.find(project_id)).has_sprint(sprint_id)

    def _epic_titles(
        self, project: Project, ticket: Ticket, changes: UpdateTicketRequest
    ) -> dict[str, str]:
        """Return the project's epic titles, after checking a new epic for the ticket."""
        titles = self._tickets.epic_titles(project.id)
        epic_id = changes.get("epic_id", ticket.epic_id)
        if epic_id == ticket.epic_id:
            return titles
        if not project.uses_epics:
            raise EpicsOff(
                f"Epics are turned off in project {project.short_name}. Turn uses_epics on first."
            )
        if epic_id is not None and epic_id not in titles:
            raise LinkInvalid("There is no such epic in this project.")
        return titles


def _without_repeats(ids: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(ids))


def _changed_needs(
    changes: UpdateTicketRequest, ticket: Ticket, graph: TicketGraph
) -> tuple[str, ...]:
    """The person cannot see hidden needs, so a new list must not remove them."""
    if "needs" not in changes:
        return ticket.needs
    return _without_repeats([*changes["needs"], *graph.hidden_needs_of(ticket)])


def _changed_parent(changes: UpdateTicketRequest, ticket: Ticket, graph: TicketGraph) -> str | None:
    """As with needs: removing a parent that is hidden was not the person's intention."""
    parent_id = changes.get("parent_id", ticket.parent_id)
    if parent_id is None and graph.parent_of(ticket) is None:
        return ticket.parent_id
    return parent_id


def _readable(ticket: Ticket, graph: TicketGraph, epics: Mapping[str, str]) -> dict[str, Value]:
    """The fields that a person can change, in words that still make sense later."""
    sprint = graph.sprint_of(ticket)
    parent = graph.parent_of(ticket)
    return {
        "title": ticket.title,
        "description": ticket.description,
        "side": ticket.side,
        "checks": list(ticket.checks),
        "priority": ticket.priority,
        "reason": ticket.reason,
        "needs": [graph.key(need) for need in graph.needs_of(ticket)],
        "parent": graph.key(parent) if parent else None,
        "sprint": sprint.title if sprint else None,
        "epic": epics.get(ticket.epic_id) if ticket.epic_id else None,
    }
