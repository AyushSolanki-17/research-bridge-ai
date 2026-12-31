"""Reads and writes tickets with the tickets they need."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import (
    ARRAY,
    Column,
    Connection,
    DateTime,
    Integer,
    MetaData,
    Row,
    Table,
    Text,
    delete,
    func,
    insert,
    or_,
    select,
    update,
)

from research_bridge_server.tickets.models import (
    Block,
    Priority,
    Side,
    Ticket,
    TicketNotice,
    TicketState,
)

_metadata = MetaData()

# The migrations own the full definition. This names only what the queries use.
tickets_table = Table(
    "tickets",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("number", Integer),
    Column("title", Text),
    Column("description", Text),
    Column("side", Text),
    Column("checks", ARRAY(Text)),
    Column("priority", Text),
    Column("reason", Text),
    Column("parent_id", Text),
    Column("sprint_id", Text),
    Column("epic_id", Text),
    Column("state", Text),
    Column("state_since", DateTime(timezone=True)),
    Column("block_note", Text),
    Column("blocked_since", DateTime(timezone=True)),
    Column("position", Integer),
    Column("version", Integer),
    Column("created_at", DateTime(timezone=True)),
    Column("created_by", Text),
)
_epics = Table(
    "epics",
    _metadata,
    Column("id", Text),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("title", Text),
)
_needs = Table(
    "ticket_needs",
    _metadata,
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("ticket_id", Text),
    Column("needed_id", Text),
)


class TicketStore:
    """Repository of tickets. It sees only the records of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def list_all(self, project_id: str) -> Sequence[Ticket]:
        """Return every ticket of a project, in the order of its column."""
        rows = self._connection.execute(
            select(tickets_table)
            .where(tickets_table.c.organization_id == self._organization_id)
            .where(tickets_table.c.project_id == project_id)
            .order_by(tickets_table.c.position, tickets_table.c.number)
        ).all()
        needs = self._needs_in(project_id)
        return [_to_ticket(row, tuple(needs[row.id])) for row in rows]

    def list_notices(self) -> Sequence[TicketNotice]:
        """Return every ticket of the organization that is in Review or blocked."""
        rows = self._connection.execute(
            select(tickets_table)
            .where(tickets_table.c.organization_id == self._organization_id)
            .where(
                or_(
                    tickets_table.c.state == TicketState.REVIEW,
                    tickets_table.c.block_note.is_not(None),
                )
            )
        )
        return [
            TicketNotice(
                id=row.id,
                project_id=row.project_id,
                number=row.number,
                title=row.title,
                side=Side(row.side),
                state=TicketState(row.state),
                state_since=row.state_since,
                block=_to_block(row),
            )
            for row in rows
        ]

    def project_of(self, ticket_id: str) -> str | None:
        """Return the ID of the ticket's project, or None if there is no such ticket."""
        project_id: str | None = self._connection.scalar(
            select(tickets_table.c.project_id)
            .where(tickets_table.c.organization_id == self._organization_id)
            .where(tickets_table.c.id == ticket_id)
        )
        return project_id

    def add(self, ticket: Ticket, created_by: str, created_at: datetime) -> None:
        """Save a new ticket."""
        self._connection.execute(
            insert(tickets_table).values(
                id=ticket.id,
                organization_id=self._organization_id,
                project_id=ticket.project_id,
                number=ticket.number,
                created_at=created_at,
                created_by=created_by,
                **_changeable_columns(ticket),
            )
        )
        self._add_needs(ticket)

    def save(self, ticket: Ticket) -> None:
        """Write a changed ticket. Lock its project first."""
        self._connection.execute(
            update(tickets_table)
            .where(tickets_table.c.organization_id == self._organization_id)
            .where(tickets_table.c.id == ticket.id)
            .values(**_changeable_columns(ticket))
        )
        self._connection.execute(
            delete(_needs)
            .where(_needs.c.organization_id == self._organization_id)
            .where(_needs.c.ticket_id == ticket.id)
        )
        self._add_needs(ticket)

    def epic_titles(self, project_id: str) -> dict[str, str]:
        """Return {epic_id: title} for the epics a ticket of this project can join."""
        rows = self._connection.execute(
            select(_epics.c.id, _epics.c.title)
            .where(_epics.c.organization_id == self._organization_id)
            .where(_epics.c.project_id == project_id)
        )
        return {row.id: row.title for row in rows}

    def make_room(self, project_id: str, state: TicketState, position: int) -> None:
        """Move every ticket of a column from this position on one place down."""
        self._connection.execute(
            update(tickets_table)
            .where(tickets_table.c.organization_id == self._organization_id)
            .where(tickets_table.c.project_id == project_id)
            .where(tickets_table.c.state == state)
            .where(tickets_table.c.position >= position)
            .values(position=tickets_table.c.position + 1)
        )

    def next_number(self, project_id: str) -> int:
        """Return the number for a new ticket. Lock the project first."""
        highest = self._connection.scalar(
            select(func.max(tickets_table.c.number))
            .where(tickets_table.c.organization_id == self._organization_id)
            .where(tickets_table.c.project_id == project_id)
        )
        return (highest or 0) + 1

    def _add_needs(self, ticket: Ticket) -> None:
        if not ticket.needs:
            return
        self._connection.execute(
            insert(_needs),
            [
                {
                    "organization_id": self._organization_id,
                    "project_id": ticket.project_id,
                    "ticket_id": ticket.id,
                    "needed_id": needed,
                }
                for needed in ticket.needs
            ],
        )

    def _needs_in(self, project_id: str) -> dict[str, list[str]]:
        rows = self._connection.execute(
            select(_needs.c.ticket_id, _needs.c.needed_id)
            .join(tickets_table, tickets_table.c.id == _needs.c.needed_id)
            .where(_needs.c.organization_id == self._organization_id)
            .where(_needs.c.project_id == project_id)
            .order_by(tickets_table.c.number)
        )
        needs: dict[str, list[str]] = defaultdict(list)
        for row in rows:
            needs[row.ticket_id].append(row.needed_id)
        return needs


def _changeable_columns(ticket: Ticket) -> dict[str, object]:
    return {
        "title": ticket.title,
        "description": ticket.description,
        "side": ticket.side,
        "checks": list(ticket.checks),
        "priority": ticket.priority,
        "reason": ticket.reason,
        "parent_id": ticket.parent_id,
        "sprint_id": ticket.sprint_id,
        "epic_id": ticket.epic_id,
        "state": ticket.state,
        "state_since": ticket.state_since,
        "block_note": ticket.block.note if ticket.block else None,
        "blocked_since": ticket.block.since if ticket.block else None,
        "position": ticket.position,
        "version": ticket.version,
    }


def _to_block(row: Row[tuple[object, ...]]) -> Block | None:
    return Block(row.block_note, row.blocked_since) if row.block_note else None


def _to_ticket(row: Row[tuple[object, ...]], needs: tuple[str, ...]) -> Ticket:
    return Ticket(
        id=row.id,
        project_id=row.project_id,
        number=row.number,
        title=row.title,
        description=row.description,
        side=Side(row.side),
        checks=tuple(row.checks),
        priority=Priority(row.priority),
        reason=row.reason,
        needs=needs,
        parent_id=row.parent_id,
        sprint_id=row.sprint_id,
        epic_id=row.epic_id,
        state=TicketState(row.state),
        state_since=row.state_since,
        block=_to_block(row),
        position=row.position,
        version=row.version,
    )
