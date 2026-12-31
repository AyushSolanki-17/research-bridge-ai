"""All tickets and sprints of one project, and the rules between them."""

from collections.abc import Iterable, Mapping, Sequence
from graphlib import CycleError, TopologicalSorter

from research_bridge_server.projects.models import Project
from research_bridge_server.tickets.errors import CircleRefused, LinkInvalid, SubtaskRefused
from research_bridge_server.tickets.models import Side, Ticket, TicketState
from research_bridge_server.tickets.sprints import Sprint, SprintOutlook, SprintStatus


def is_shown(side: Side, project: Project) -> bool:
    """Whether the part of this side is turned on. Shared work is always shown."""
    return side.part is None or side.part in project.parts


class Board:
    """Reads one project as a whole. It never changes anything.

    Tickets of a part that is turned off are hidden. They hold nothing up, because one part must
    work fully without the other, but they still count when we look for circles. Otherwise a
    circle would appear on the day the part is turned on again.
    """

    def __init__(
        self, project: Project, tickets: Iterable[Ticket], sprints: Iterable[Sprint]
    ) -> None:
        self._project = project
        self._all = {ticket.id: ticket for ticket in tickets}
        self._sprints = {sprint.id: sprint for sprint in sprints}
        self.shown = [ticket for ticket in self._all.values() if is_shown(ticket.side, project)]
        self._shown_ids = {ticket.id for ticket in self.shown}

    def key(self, ticket: Ticket) -> str:
        """The name that people use, such as LAB-15."""
        return f"{self._project.short_name}-{ticket.number}"

    def all_in(self, state: TicketState) -> list[Ticket]:
        """Return every ticket in a column, also hidden ones, which keep their places."""
        return [ticket for ticket in self._all.values() if ticket.state is state]

    def sprint_of(self, ticket: Ticket) -> Sprint | None:
        """Return the ticket's sprint."""
        return self._sprints[ticket.sprint_id] if ticket.sprint_id else None

    def parent_of(self, ticket: Ticket) -> Ticket | None:
        """Return the shown ticket that this one is a part of."""
        is_visible = ticket.parent_id in self._shown_ids
        return self._all[ticket.parent_id] if ticket.parent_id and is_visible else None

    def subtasks_of(self, ticket: Ticket) -> list[Ticket]:
        """Return the shown tickets that are parts of this one."""
        return [other for other in self.shown if other.parent_id == ticket.id]

    def needs_of(self, ticket: Ticket) -> list[Ticket]:
        """Return the shown tickets that this one needs."""
        return [self._all[needed] for needed in ticket.needs if needed in self._shown_ids]

    def hidden_needs_of(self, ticket: Ticket) -> list[str]:
        """Return the IDs of needed tickets that are hidden now."""
        return [needed for needed in ticket.needs if needed not in self._shown_ids]

    def open_needs_of(self, ticket: Ticket) -> list[str]:
        """Return the keys of needed tickets that are not Done."""
        return [self.key(need) for need in self._unfinished_needs(ticket)]

    def open_needs_ahead_of(self, ticket: Ticket) -> list[str]:
        """As `open_needs_of`, but a needed ticket in Review in the same sprint is enough."""
        return [
            self.key(need)
            for need in self._unfinished_needs(ticket)
            if not _is_in_review_beside(need, ticket)
        ]

    def has_sprint(self, sprint_id: str) -> bool:
        """Whether the sprint belongs to this project."""
        return sprint_id in self._sprints

    def can_start(self, ticket: Ticket) -> bool:
        """Whether a person can start it now."""
        return ticket.can_start(self.open_needs_of(ticket))

    def require_valid_links(self, ticket: Ticket) -> None:
        """Check a new or changed ticket against the others, before it is saved.

        Raises LinkInvalid, SubtaskRefused or CircleRefused.
        """
        if ticket.sprint_id is not None and ticket.sprint_id not in self._sprints:
            raise LinkInvalid("The chosen sprint is not in this project.")
        if any(needed not in self._all for needed in ticket.needs):
            raise LinkInvalid("A needed ticket is not in this project.")
        self._require_valid_parent(ticket)

        after = {**self._all, ticket.id: ticket}
        ticket_circle = _find_circle({id_: entry.needs for id_, entry in after.items()})
        if ticket_circle:
            keys = " needs ".join(self.key(after[id_]) for id_ in ticket_circle)
            raise CircleRefused(f"These tickets would wait for each other: {keys}.")
        sprint_circle = _find_circle(self._sprint_needs(after.values(), after))
        if sprint_circle:
            titles = " needs ".join(f'"{self._sprints[id_].title}"' for id_ in sprint_circle)
            raise CircleRefused(
                f"These sprints would wait for each other: {titles}. Put the tickets in other "
                "sprints first."
            )

    def _require_valid_parent(self, ticket: Ticket) -> None:
        if ticket.parent_id is None:
            return
        parent = self._all.get(ticket.parent_id)
        if parent is None:
            raise LinkInvalid("The parent ticket is not in this project.")
        if parent.id == ticket.id:
            raise SubtaskRefused("A ticket cannot be a subtask of itself.")
        if parent.parent_id:
            raise SubtaskRefused(
                f"{self.key(parent)} is a subtask itself, so it cannot have subtasks."
            )
        if any(other.parent_id == ticket.id for other in self._all.values()):
            raise SubtaskRefused("This ticket has subtasks, so it cannot become one.")

    def outlooks(self) -> list[SprintOutlook]:
        """Return every sprint in its order, with whether it can start."""
        needs = self._sprint_needs(self.shown, {ticket.id: ticket for ticket in self.shown})
        columns: dict[str, int] = {}
        for sprint_id in TopologicalSorter(needs).static_order():
            columns[sprint_id] = max((columns[need] + 1 for need in needs[sprint_id]), default=0)
        return [
            self._outlook(sprint, needs[sprint.id], columns[sprint.id])
            for sprint in sorted(self._sprints.values(), key=lambda sprint: sprint.order)
        ]

    def _outlook(self, sprint: Sprint, needs: Iterable[str], column: int) -> SprintOutlook:
        tickets = [ticket for ticket in self.shown if ticket.sprint_id == sprint.id]
        done_count = sum(ticket.state is TicketState.DONE for ticket in tickets)
        waiting_for = self._waiting_for(sprint, tickets)
        return SprintOutlook(
            sprint=sprint,
            status=_status(tickets, waiting_for),
            waiting_for=waiting_for,
            needs=tuple(sorted(needs, key=lambda need: self._sprints[need].order)),
            column=column,
            ticket_count=len(tickets),
            done_count=done_count,
        )

    def _waiting_for(self, sprint: Sprint, tickets: Sequence[Ticket]) -> tuple[str, ...]:
        names: dict[str, None] = {}  # keeps the order and drops repeats
        for ticket in tickets:
            for need in self._unfinished_needs(ticket):
                needed_sprint = self.sprint_of(need)
                if needed_sprint is None:
                    names[f"{self.key(need)} {need.title}"] = None
                elif needed_sprint.id != sprint.id:
                    names[needed_sprint.title] = None
        return tuple(names)

    def _unfinished_needs(self, ticket: Ticket) -> list[Ticket]:
        return [need for need in self.needs_of(ticket) if need.state is not TicketState.DONE]

    def _sprint_needs(
        self, tickets: Iterable[Ticket], known: Mapping[str, Ticket]
    ) -> dict[str, set[str]]:
        """Return which sprints each sprint needs, from the needs of its tickets."""
        needs: dict[str, set[str]] = {sprint_id: set() for sprint_id in self._sprints}
        for ticket in tickets:
            if not ticket.sprint_id:
                continue
            for needed in ticket.needs:
                needed_sprint = known[needed].sprint_id if needed in known else None
                if needed_sprint and needed_sprint != ticket.sprint_id:
                    needs[ticket.sprint_id].add(needed_sprint)
        return needs


def _status(tickets: Sequence[Ticket], waiting_for: Sequence[str]) -> SprintStatus:
    states = {ticket.state for ticket in tickets}
    if states == {TicketState.DONE}:
        return SprintStatus.DONE
    if states - {TicketState.TODO}:
        return SprintStatus.STARTED
    return SprintStatus.WAITING if waiting_for else SprintStatus.READY


def _find_circle(needs: Mapping[str, Iterable[str]]) -> list[str]:
    """Return IDs where each one needs the next and the last is the first, or an empty list."""
    try:
        TopologicalSorter(needs).prepare()
    except CycleError as error:
        # Python lists the needed one first.
        circle: list[str] = error.args[1]
        return circle[::-1]
    return []


def _is_in_review_beside(need: Ticket, ticket: Ticket) -> bool:
    if ticket.sprint_id is None or need.sprint_id != ticket.sprint_id:
        return False
    return need.state is TicketState.REVIEW
