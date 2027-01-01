"""Moves tickets through their steps, and blocks and unblocks them."""

from dataclasses import replace

from research_bridge_server.change_history.models import ChangeKind
from research_bridge_server.tickets.editor import TicketEditor, TicketInProject
from research_bridge_server.tickets.exceptions import MoveRefused
from research_bridge_server.tickets.graph import TicketGraph, end_of
from research_bridge_server.tickets.models import Ticket, TicketState
from research_bridge_server.tickets.repository import TicketRepository
from research_bridge_server.tickets.schemas import BlockTicketRequest, MoveTicketRequest


class TicketProgressService:
    """Changes the state of tickets, one step at a time."""

    def __init__(self, tickets: TicketRepository, editor: TicketEditor) -> None:
        self._tickets = tickets
        self._editor = editor

    def move(self, ticket_id: str, move: MoveTicketRequest) -> TicketInProject:
        """Move a ticket one step, or to another place in its column.

        Raises TicketNotFound, TicketChangedMeanwhile, PartTurnedOff or MoveRefused.
        """
        project, graph, ticket = self._editor.lock(ticket_id, move["version"])
        state = move["to"]
        if state is ticket.state:
            moved = ticket
            kind, text = ChangeKind.REORDERED, f"Changed its place in {state.label}"
        else:
            moved = ticket.move_to(state, graph.open_needs_of(ticket), self._editor.now)
            kind, text = ChangeKind.MOVED, _moved_text(ticket, state)

        position = _place(graph, ticket, state, move.get("before"))
        self._tickets.make_room(project.id, state, position)
        self._editor.save(replace(moved, position=position), kind, text)
        return self._editor.show(ticket_id, project)

    def start_in_sprint(self, ticket_id: str, version: int) -> TicketInProject:
        """Start a To do ticket. Inside its sprint, a needed ticket in Review is enough.

        Raises TicketNotFound, TicketChangedMeanwhile, PartTurnedOff or MoveRefused.
        """
        project, graph, ticket = self._editor.lock(ticket_id, version)
        if ticket.sprint_id is not None:
            self._editor.sprints.start_if_planned(ticket.sprint_id)
        state = TicketState.IN_PROGRESS
        moved = ticket.move_to(state, graph.open_needs_ahead_of(ticket), self._editor.now)
        position = _place(graph, ticket, state, None)
        self._tickets.make_room(project.id, state, position)
        self._editor.save(
            replace(moved, position=position), ChangeKind.MOVED, _moved_text(ticket, state)
        )
        return self._editor.show(ticket_id, project)

    def submit_for_review(self, ticket_id: str) -> None:
        """Bring a ticket in progress to Review. One that is there already stays there.

        Raises TicketNotFound, PartTurnedOff or MoveRefused.
        """
        ticket = self._editor.find(ticket_id).ticket
        if ticket.state is TicketState.IN_PROGRESS:
            self.move(ticket_id, {"to": TicketState.REVIEW, "version": ticket.version})
        elif ticket.state is not TicketState.REVIEW:
            raise MoveRefused(
                f"The ticket is in {ticket.state.label}, so it cannot go to Review. Ask the person."
            )

    def block(self, ticket_id: str, block: BlockTicketRequest) -> TicketInProject:
        """Say why a ticket cannot go on.

        Raises TicketNotFound, TicketChangedMeanwhile, PartTurnedOff or BlockRefused.
        """
        project, _, ticket = self._editor.lock(ticket_id, block["version"])
        blocked = ticket.block_because(block["note"], self._editor.now)
        self._editor.save(blocked, ChangeKind.BLOCKED, f"Blocked: {block['note']}")
        return self._editor.show(ticket_id, project)

    def unblock(self, ticket_id: str, version: int) -> TicketInProject:
        """Let a ticket go on.

        Raises TicketNotFound, TicketChangedMeanwhile, PartTurnedOff or BlockRefused.
        """
        project, _, ticket = self._editor.lock(ticket_id, version)
        self._editor.save(ticket.unblock(), ChangeKind.UNBLOCKED, "Unblocked")
        return self._editor.show(ticket_id, project)


def _moved_text(ticket: Ticket, state: TicketState) -> str:
    return f"Moved from {ticket.state.label} to {state.label}"


def _place(graph: TicketGraph, ticket: Ticket, state: TicketState, before: str | None) -> int:
    """Return the new position in the column. Raises MoveRefused."""
    if before is None:
        return end_of(graph, state)
    for other in graph.shown:
        if other.id == before and other.state is state and other.id != ticket.id:
            return other.position
    raise MoveRefused(
        f"The ticket that you put it in front of is not in {state.label} any more. Load the "
        "board again."
    )
