"""All tickets of one project with their sprints, and how they depend on each other."""

from collections import defaultdict
from collections.abc import Iterable

from research_bridge_server.projects.models import Project
from research_bridge_server.sprints.models import Sprint
from research_bridge_server.tickets.models import Side, Ticket, TicketState


def is_shown(side: Side, project: Project) -> bool:
    """Whether the part of this side is turned on. Shared work is always shown."""
    return side.part is None or side.part in project.parts


class TicketGraph:
    """Reads one project as a whole. It never changes anything.

    Tickets of a part that is turned off are hidden. They hold nothing up, because one part must
    work fully without the other, but they still count when we look for circles. Otherwise a
    circle would appear on the day the part is turned on again.
    """

    def __init__(
        self, project: Project, tickets: Iterable[Ticket], sprints: Iterable[Sprint]
    ) -> None:
        self._project = project
        self.all = {ticket.id: ticket for ticket in tickets}
        self.sprints = {sprint.id: sprint for sprint in sprints}
        self.shown = [ticket for ticket in self.all.values() if is_shown(ticket.side, project)]
        self._shown_ids = {ticket.id for ticket in self.shown}
        # Built once, so that reading a whole project stays linear in its tickets.
        self._subtasks: dict[str, list[Ticket]] = defaultdict(list)
        for ticket in self.shown:
            if ticket.parent_id:
                self._subtasks[ticket.parent_id].append(ticket)

    def key(self, ticket: Ticket) -> str:
        """The name that people use, such as LAB-15."""
        return f"{self._project.short_name}-{ticket.number}"

    def all_in(self, state: TicketState) -> list[Ticket]:
        """Return every ticket in a column, also hidden ones, which keep their places."""
        return [ticket for ticket in self.all.values() if ticket.state is state]

    def sprint_of(self, ticket: Ticket) -> Sprint | None:
        """Return the ticket's sprint."""
        return self.sprints[ticket.sprint_id] if ticket.sprint_id else None

    def parent_of(self, ticket: Ticket) -> Ticket | None:
        """Return the shown ticket that this one is a part of."""
        is_visible = ticket.parent_id in self._shown_ids
        return self.all[ticket.parent_id] if ticket.parent_id and is_visible else None

    def subtasks_of(self, ticket: Ticket) -> list[Ticket]:
        """Return the shown tickets that are parts of this one."""
        return self._subtasks.get(ticket.id, [])

    def needs_of(self, ticket: Ticket) -> list[Ticket]:
        """Return the shown tickets that this one needs."""
        return [self.all[needed] for needed in ticket.needs if needed in self._shown_ids]

    def hidden_needs_of(self, ticket: Ticket) -> list[str]:
        """Return the IDs of needed tickets that are hidden now."""
        return [needed for needed in ticket.needs if needed not in self._shown_ids]

    def open_needs_of(self, ticket: Ticket) -> list[str]:
        """Return the keys of needed tickets that are not Done."""
        return [self.key(need) for need in self.unfinished_needs(ticket)]

    def open_needs_ahead_of(self, ticket: Ticket) -> list[str]:
        """As `open_needs_of`, but a needed ticket in Review in the same sprint is enough."""
        return [
            self.key(need)
            for need in self.unfinished_needs(ticket)
            if not _is_in_review_beside(need, ticket)
        ]

    def has_sprint(self, sprint_id: str) -> bool:
        """Whether the sprint belongs to this project."""
        return sprint_id in self.sprints

    def can_start(self, ticket: Ticket) -> bool:
        """Whether a person can start it now."""
        return ticket.can_start(self.open_needs_of(ticket))

    def unfinished_needs(self, ticket: Ticket) -> list[Ticket]:
        """Return the shown tickets that this one needs and that are not Done."""
        return [need for need in self.needs_of(ticket) if need.state is not TicketState.DONE]


def _is_in_review_beside(need: Ticket, ticket: Ticket) -> bool:
    if ticket.sprint_id is None or need.sprint_id != ticket.sprint_id:
        return False
    return need.state is TicketState.REVIEW


def end_of(graph: TicketGraph, state: TicketState) -> int:
    """Return the first free position at the end of a column."""
    return max((entry.position + 1 for entry in graph.all_in(state)), default=0)
