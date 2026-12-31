"""Which links between tickets are allowed."""

from collections.abc import Iterable, Mapping
from graphlib import CycleError, TopologicalSorter

from research_bridge_server.tickets.exceptions import CircleRefused, LinkInvalid, SubtaskRefused
from research_bridge_server.tickets.graph import TicketGraph
from research_bridge_server.tickets.models import Ticket
from research_bridge_server.tickets.sprint_progress import sprint_needs


def require_valid_links(graph: TicketGraph, ticket: Ticket) -> None:
    """Check a new or changed ticket against the others, before it is saved.

    Raises LinkInvalid, SubtaskRefused or CircleRefused.
    """
    if ticket.sprint_id is not None and ticket.sprint_id not in graph.sprints:
        raise LinkInvalid("The chosen sprint is not in this project.")
    if any(needed not in graph.all for needed in ticket.needs):
        raise LinkInvalid("A needed ticket is not in this project.")
    _require_valid_parent(graph, ticket)

    after = {**graph.all, ticket.id: ticket}
    ticket_circle = _find_circle({id_: entry.needs for id_, entry in after.items()})
    if ticket_circle:
        keys = " needs ".join(graph.key(after[id_]) for id_ in ticket_circle)
        raise CircleRefused(f"These tickets would wait for each other: {keys}.")
    sprint_circle = _find_circle(sprint_needs(graph.sprints, after))
    if sprint_circle:
        titles = " needs ".join(f'"{graph.sprints[id_].title}"' for id_ in sprint_circle)
        raise CircleRefused(
            f"These sprints would wait for each other: {titles}. Put the tickets in other "
            "sprints first."
        )


def _require_valid_parent(graph: TicketGraph, ticket: Ticket) -> None:
    if ticket.parent_id is None:
        return
    parent = graph.all.get(ticket.parent_id)
    if parent is None:
        raise LinkInvalid("The parent ticket is not in this project.")
    if parent.id == ticket.id:
        raise SubtaskRefused("A ticket cannot be a subtask of itself.")
    if parent.parent_id:
        raise SubtaskRefused(
            f"{graph.key(parent)} is a subtask itself, so it cannot have subtasks."
        )
    if any(other.parent_id == ticket.id for other in graph.all.values()):
        raise SubtaskRefused("This ticket has subtasks, so it cannot become one.")


def _find_circle(needs: Mapping[str, Iterable[str]]) -> list[str]:
    """Return IDs where each one needs the next and the last is the first, or an empty list."""
    try:
        TopologicalSorter(needs).prepare()
    except CycleError as error:
        # Python lists the needed one first.
        circle: list[str] = error.args[1]
        return circle[::-1]
    return []
