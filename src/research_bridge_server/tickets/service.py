"""What a person can do with tickets. Web routes and other areas call this."""

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Connection

from research_bridge_server.accounts.person import Person
from research_bridge_server.projects.models import Project
from research_bridge_server.projects.service import ProjectService
from research_bridge_server.tickets.board import Board, is_shown
from research_bridge_server.tickets.errors import EpicsOff, LinkInvalid, MoveRefused, TicketNotFound
from research_bridge_server.tickets.history import (
    ChangeKind,
    HistoryLine,
    HistoryStore,
    RecentChange,
    Value,
    compare,
)
from research_bridge_server.tickets.inputs import Move, NewBlock, NewTicket, TicketChanges
from research_bridge_server.tickets.models import (
    Priority,
    Side,
    Ticket,
    TicketNotice,
    TicketState,
)
from research_bridge_server.tickets.sprint_store import SprintStore
from research_bridge_server.tickets.store import TicketStore

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class TicketFilter:
    """Which tickets to list. None means all."""

    side: Side | None = None
    state: TicketState | None = None
    sprint: str | None = None
    can_start: bool | None = None

    def fits(self, ticket: Ticket, board: Board) -> bool:
        """Whether the ticket has everything that was asked for."""
        wanted_and_found = (
            (self.side, ticket.side),
            (self.state, ticket.state),
            (self.sprint, ticket.sprint_id),
            (self.can_start, board.can_start(ticket)),
        )
        return all(wanted is None or wanted == found for wanted, found in wanted_and_found)


@dataclass(frozen=True, slots=True)
class TicketOnBoard:
    """A ticket with the board that knows the tickets around it."""

    ticket: Ticket
    board: Board


class TicketService:
    """Tickets of the person's organization, inside one transaction.

    Every change locks the project first. So changes to one project happen one after the other,
    and numbers, places and circles are always checked against the newest tickets.
    """

    def __init__(
        self, connection: Connection, person: Person, now: datetime, projects: ProjectService
    ) -> None:
        self._tickets = TicketStore(connection, person.organization_id)
        self._sprints = SprintStore(connection, person.organization_id)
        self._history = HistoryStore(connection, person.organization_id)
        self._connection = connection
        self._organization_id = person.organization_id
        self._projects = projects
        self._person = person
        self._now = now

    def find_all(self, project_id: str, wanted: TicketFilter) -> Sequence[TicketOnBoard]:
        """Return the shown tickets that fit, in the order of their columns.

        Raises ProjectNotFound.
        """
        board = self._board(self._projects.find(project_id))
        return [TicketOnBoard(entry, board) for entry in board.shown if wanted.fits(entry, board)]

    def find(self, ticket_id: str) -> TicketOnBoard:
        """Return one ticket. Raises TicketNotFound, or PartTurnedOff if it is hidden."""
        project = self._projects.find(self._project_of(ticket_id))
        return self._shown(ticket_id, project)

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

    def create(self, project_id: str, new: NewTicket) -> TicketOnBoard:
        """Add a ticket at the end of To do.

        Raises ProjectNotFound, PartTurnedOff, LinkInvalid, SubtaskRefused or CircleRefused.
        """
        project = self._projects.lock(project_id)
        _require_side(project, new["side"])
        board = self._board(project)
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
            position=_end_of(board, TicketState.TODO),
            state_since=self._now,
        )
        board.require_valid_links(ticket)
        self._tickets.add(ticket, created_by=self._person.id, created_at=self._now)
        self._remember(ticket, self._line(ChangeKind.CREATED, "Created"))
        return self._shown(ticket.id, project)

    def change(self, ticket_id: str, changes: TicketChanges) -> TicketOnBoard:
        """Change the fields that are sent.

        Raises TicketNotFound, TicketChangedMeanwhile, PartTurnedOff, ChecksMissing, LinkInvalid,
        SubtaskRefused or CircleRefused.
        """
        project, board, ticket = self._lock(ticket_id, changes["version"])
        _require_side(project, changes.get("side", ticket.side))
        epics = self._epic_titles(project, ticket, changes)
        changed = replace(
            ticket,
            title=changes.get("title", ticket.title),
            description=changes.get("description", ticket.description),
            side=changes.get("side", ticket.side),
            checks=tuple(changes.get("checks", ticket.checks)),
            priority=changes.get("priority", ticket.priority),
            reason=changes.get("reason", ticket.reason),
            needs=_changed_needs(changes, ticket, board),
            parent_id=_changed_parent(changes, ticket, board),
            sprint_id=changes.get("sprint_id", ticket.sprint_id),
            epic_id=changes.get("epic_id", ticket.epic_id),
        )
        board.require_valid_links(changed)

        after = Board(project, [*board.shown, changed], self._sprints.list_all(project.id))
        fields = compare(_readable(ticket, board, epics), _readable(changed, after, epics))
        if fields:
            names = ", ".join(change.field for change in fields)
            line = self._line(ChangeKind.CHANGED, f"Changed {names}")
            self._save(changed, replace(line, changes=fields))
        return self._shown(ticket_id, project)

    def move(self, ticket_id: str, move: Move) -> TicketOnBoard:
        """Move a ticket one step, or to another place in its column.

        Raises TicketNotFound, TicketChangedMeanwhile, PartTurnedOff or MoveRefused.
        """
        project, board, ticket = self._lock(ticket_id, move["version"])
        state = move["to"]
        if state is ticket.state:
            moved = ticket
            line = self._line(ChangeKind.REORDERED, f"Changed its place in {state.label}")
        else:
            moved = ticket.move_to(state, board.open_needs_of(ticket), self._now)
            text = f"Moved from {ticket.state.label} to {state.label}"
            line = self._line(ChangeKind.MOVED, text)

        position = _place(board, ticket, state, move.get("before"))
        self._tickets.make_room(project.id, state, position)
        self._save(replace(moved, position=position), line)
        return self._shown(ticket_id, project)

    def start_in_sprint(self, ticket_id: str, version: int) -> TicketOnBoard:
        """Start a To do ticket. Inside its sprint, a needed ticket in Review is enough.

        Raises TicketNotFound, TicketChangedMeanwhile, PartTurnedOff or MoveRefused.
        """
        project, board, ticket = self._lock(ticket_id, version)
        state = TicketState.IN_PROGRESS
        moved = ticket.move_to(state, board.open_needs_ahead_of(ticket), self._now)
        text = f"Moved from {ticket.state.label} to {state.label}"
        position = _place(board, ticket, state, None)
        self._tickets.make_room(project.id, state, position)
        self._save(replace(moved, position=position), self._line(ChangeKind.MOVED, text))
        return self._shown(ticket_id, project)

    def has_sprint(self, project_id: str, sprint_id: str) -> bool:
        """Whether the sprint belongs to the project. Raises ProjectNotFound."""
        return self._board(self._projects.find(project_id)).has_sprint(sprint_id)

    def block(self, ticket_id: str, block: NewBlock) -> TicketOnBoard:
        """Say why a ticket cannot go on.

        Raises TicketNotFound, TicketChangedMeanwhile, PartTurnedOff or BlockRefused.
        """
        project, _, ticket = self._lock(ticket_id, block["version"])
        blocked = ticket.block_because(block["note"], self._now)
        self._save(blocked, self._line(ChangeKind.BLOCKED, f"Blocked: {block['note']}"))
        return self._shown(ticket_id, project)

    def unblock(self, ticket_id: str, version: int) -> TicketOnBoard:
        """Let a ticket go on.

        Raises TicketNotFound, TicketChangedMeanwhile, PartTurnedOff or BlockRefused.
        """
        project, _, ticket = self._lock(ticket_id, version)
        self._save(ticket.unblock(), self._line(ChangeKind.UNBLOCKED, "Unblocked"))
        return self._shown(ticket_id, project)

    def _lock(self, ticket_id: str, version: int) -> tuple[Project, Board, Ticket]:
        """Return the newest records, after checking that the person saw this version."""
        project = self._projects.lock(self._project_of(ticket_id))
        found = self._shown(ticket_id, project)
        found.ticket.require_version(version)
        return project, found.board, found.ticket

    def _epic_titles(
        self, project: Project, ticket: Ticket, changes: TicketChanges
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

    def _project_of(self, ticket_id: str) -> str:
        project_id = self._tickets.project_of(ticket_id)
        if project_id is None:
            raise TicketNotFound("There is no such ticket. It may be in another organization.")
        return project_id

    def _shown(self, ticket_id: str, project: Project) -> TicketOnBoard:
        tickets = self._tickets.list_all(project.id)
        ticket = next(entry for entry in tickets if entry.id == ticket_id)
        _require_side(project, ticket.side)
        return TicketOnBoard(ticket, Board(project, tickets, self._sprints.list_all(project.id)))

    def _board(self, project: Project) -> Board:
        tickets = self._tickets.list_all(project.id)
        return Board(project, tickets, self._sprints.list_all(project.id))

    def _save(self, ticket: Ticket, line: HistoryLine) -> None:
        self._tickets.save(replace(ticket, version=ticket.version + 1))
        self._remember(ticket, line)

    def _line(self, kind: ChangeKind, text: str) -> HistoryLine:
        return HistoryLine(self._now, self._person.id, kind, text)

    def _remember(self, ticket: Ticket, line: HistoryLine) -> None:
        self._history.add(ticket.project_id, line, ticket_id=ticket.id)
        logger.info(
            "ticket %s", line.kind, extra={"ticket_id": ticket.id, "project_id": ticket.project_id}
        )


def _require_side(project: Project, side: Side) -> None:
    if side.part:
        project.require_part(side.part)


def _without_repeats(ids: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(ids))


def _changed_needs(changes: TicketChanges, ticket: Ticket, board: Board) -> tuple[str, ...]:
    """The person cannot see hidden needs, so a new list must not remove them."""
    if "needs" not in changes:
        return ticket.needs
    return _without_repeats([*changes["needs"], *board.hidden_needs_of(ticket)])


def _changed_parent(changes: TicketChanges, ticket: Ticket, board: Board) -> str | None:
    """As with needs: removing a parent that is hidden was not the person's intention."""
    parent_id = changes.get("parent_id", ticket.parent_id)
    if parent_id is None and board.parent_of(ticket) is None:
        return ticket.parent_id
    return parent_id


def _place(board: Board, ticket: Ticket, state: TicketState, before: str | None) -> int:
    """Return the new position in the column. Raises MoveRefused."""
    if before is None:
        return _end_of(board, state)
    for other in board.shown:
        if other.id == before and other.state is state and other.id != ticket.id:
            return other.position
    raise MoveRefused(
        f"The ticket that you put it in front of is not in {state.label} any more. Load the "
        "board again."
    )


def _end_of(board: Board, state: TicketState) -> int:
    return max((entry.position + 1 for entry in board.all_in(state)), default=0)


def _readable(ticket: Ticket, board: Board, epics: Mapping[str, str]) -> dict[str, Value]:
    """The fields that a person can change, in words that still make sense later."""
    sprint = board.sprint_of(ticket)
    parent = board.parent_of(ticket)
    return {
        "title": ticket.title,
        "description": ticket.description,
        "side": ticket.side,
        "checks": list(ticket.checks),
        "priority": ticket.priority,
        "reason": ticket.reason,
        "needs": [board.key(need) for need in board.needs_of(ticket)],
        "parent": board.key(parent) if parent else None,
        "sprint": sprint.title if sprint else None,
        "epic": epics.get(ticket.epic_id) if ticket.epic_id else None,
    }
