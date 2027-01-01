"""Works out from its tickets whether a sprint can start."""

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from graphlib import TopologicalSorter

from sqlalchemy import Connection

from research_bridge_server.projects.models import Project
from research_bridge_server.sprints.models import (
    Sprint,
    SprintOutlook,
    SprintStatus,
    StateCounts,
)
from research_bridge_server.tickets.graph import TicketGraph
from research_bridge_server.tickets.models import Ticket, TicketState
from research_bridge_server.tickets.repository import TicketRepository


class TicketSprintProgress:
    """Adapter: answers the `SprintProgress` port of the sprints area."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._tickets = TicketRepository(connection, organization_id)

    def outlooks(self, project: Project, sprints: Sequence[Sprint]) -> Sequence[SprintOutlook]:
        """Return every sprint in its order, with whether it can start."""
        return _outlooks(TicketGraph(project, self._tickets.list_all(project.id), sprints))

    def ticket_ids_in(self, project: Project, sprint_id: str) -> Sequence[str]:
        """Return the IDs of all shown tickets in this sprint, ordered by ticket number."""
        graph = TicketGraph(project, self._tickets.list_all(project.id), ())
        in_sprint = [ticket for ticket in graph.shown if ticket.sprint_id == sprint_id]
        in_sprint.sort(key=lambda ticket: ticket.number)
        return [ticket.id for ticket in in_sprint]

    def move_unfinished(
        self, project: Project, from_sprint_id: str, to_sprint_id: str | None
    ) -> Sequence[str]:
        """Move every unfinished ticket to another sprint (or None) and return moved IDs."""
        return self._tickets.move_unfinished_in_sprint(project.id, from_sprint_id, to_sprint_id)


def sprint_needs(sprint_ids: Iterable[str], tickets: Mapping[str, Ticket]) -> dict[str, set[str]]:
    """Return which sprints each sprint needs, from the needs of its tickets."""
    needs: dict[str, set[str]] = {sprint_id: set() for sprint_id in sprint_ids}
    for ticket in tickets.values():
        if not ticket.sprint_id:
            continue
        for needed in ticket.needs:
            needed_sprint = tickets[needed].sprint_id if needed in tickets else None
            if needed_sprint and needed_sprint != ticket.sprint_id:
                needs[ticket.sprint_id].add(needed_sprint)
    return needs


def _outlooks(graph: TicketGraph) -> list[SprintOutlook]:
    """Return every sprint in its order, with whether it can start."""
    needs = sprint_needs(graph.sprints, {ticket.id: ticket for ticket in graph.shown})
    columns: dict[str, int] = {}
    for sprint_id in TopologicalSorter(needs).static_order():
        columns[sprint_id] = max((columns[need] + 1 for need in needs[sprint_id]), default=0)
    tickets: dict[str, list[Ticket]] = defaultdict(list)
    for ticket in graph.shown:
        if ticket.sprint_id:
            tickets[ticket.sprint_id].append(ticket)
    return [
        _outlook(graph, sprint, tickets[sprint.id], (needs[sprint.id], columns[sprint.id]))
        for sprint in sorted(graph.sprints.values(), key=lambda sprint: sprint.order)
    ]


def _outlook(
    graph: TicketGraph, sprint: Sprint, tickets: Sequence[Ticket], place: tuple[Iterable[str], int]
) -> SprintOutlook:
    needs, column = place
    counts = _state_counts(tickets)
    waiting_for = _waiting_for(graph, sprint, tickets)
    return SprintOutlook(
        sprint=sprint,
        status=_status(tickets, waiting_for),
        waiting_for=waiting_for,
        needs=tuple(sorted(needs, key=lambda need: graph.sprints[need].order)),
        column=column,
        ticket_count=len(tickets),
        done_count=counts.done,
        counts=counts,
    )


def _state_counts(tickets: Sequence[Ticket]) -> StateCounts:
    todo = in_progress = review = done = 0
    for ticket in tickets:
        if ticket.state is TicketState.TODO:
            todo += 1
        elif ticket.state is TicketState.IN_PROGRESS:
            in_progress += 1
        elif ticket.state is TicketState.REVIEW:
            review += 1
        elif ticket.state is TicketState.DONE:
            done += 1
    return StateCounts(todo=todo, in_progress=in_progress, review=review, done=done)


def _waiting_for(graph: TicketGraph, sprint: Sprint, tickets: Sequence[Ticket]) -> tuple[str, ...]:
    names: dict[str, None] = {}  # keeps the order and drops repeats
    for ticket in tickets:
        for need in graph.unfinished_needs(ticket):
            needed_sprint = graph.sprint_of(need)
            if needed_sprint is None:
                names[f"{graph.key(need)} {need.title}"] = None
            elif needed_sprint.id != sprint.id:
                names[needed_sprint.title] = None
    return tuple(names)


def _status(tickets: Sequence[Ticket], waiting_for: Sequence[str]) -> SprintStatus:
    states = {ticket.state for ticket in tickets}
    if states == {TicketState.DONE}:
        return SprintStatus.DONE
    if states - {TicketState.TODO}:
        return SprintStatus.STARTED
    return SprintStatus.WAITING if waiting_for else SprintStatus.READY
