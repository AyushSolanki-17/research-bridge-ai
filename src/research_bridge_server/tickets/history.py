"""The history of tickets and sprints. Lines are only added. PostgreSQL refuses to change one."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    Column,
    Connection,
    DateTime,
    MetaData,
    Table,
    Text,
    insert,
    select,
    tuple_,
)
from sqlalchemy.dialects.postgresql import JSONB

from research_bridge_server.tickets.models import Side
from research_bridge_server.tickets.store import tickets_table

type Value = str | int | list[str] | None
"""A field as people read it: names and ticket numbers, not IDs."""

LONGEST_ANSWER = 200
"""The newest lines that one ticket shows."""


class ChangeKind(StrEnum):
    """What happened."""

    CREATED = "created"
    CHANGED = "changed"
    MOVED = "moved"
    REORDERED = "reordered"
    BLOCKED = "blocked"
    UNBLOCKED = "unblocked"


@dataclass(frozen=True, slots=True)
class FieldChange:
    """One field before and after."""

    field: str
    before: Value
    after: Value


@dataclass(frozen=True, slots=True)
class HistoryLine:
    """One change by one person."""

    at: datetime
    person_id: str
    kind: ChangeKind
    text: str
    changes: tuple[FieldChange, ...] = ()
    person_name: str = "You"


@dataclass(frozen=True, slots=True)
class RecentChange:
    """One change to a ticket, with enough to recognise the ticket."""

    id: str
    """The ticket's ID."""
    project_id: str
    number: int
    title: str
    text: str
    at: datetime


def compare(before: Mapping[str, Value], after: Mapping[str, Value]) -> tuple[FieldChange, ...]:
    """Return the fields that differ."""
    return tuple(
        FieldChange(field, before[field], value)
        for field, value in after.items()
        if before[field] != value
    )


history_table = Table(
    "ticket_history",
    MetaData(),
    Column("id", BigInteger),
    Column("organization_id", Text),
    Column("project_id", Text),
    Column("ticket_id", Text),
    Column("sprint_id", Text),
    Column("at", DateTime(timezone=True)),
    Column("person_id", Text),
    Column("kind", Text),
    Column("text", Text),
    Column("changes", JSONB),
)


class HistoryStore:
    """Repository of history lines. It sees only the records of one organization."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._connection = connection
        self._organization_id = organization_id

    def add(
        self,
        project_id: str,
        line: HistoryLine,
        *,
        ticket_id: str | None = None,
        sprint_id: str | None = None,
    ) -> None:
        """Save one line about a ticket or a sprint."""
        self._connection.execute(
            insert(history_table).values(
                organization_id=self._organization_id,
                project_id=project_id,
                ticket_id=ticket_id,
                sprint_id=sprint_id,
                at=line.at,
                person_id=line.person_id,
                kind=line.kind,
                text=line.text,
                changes=[
                    {"field": change.field, "before": change.before, "after": change.after}
                    for change in line.changes
                ],
            )
        )

    def list_recent(
        self, project_ids: Sequence[str], hidden: Sequence[tuple[str, Side]], limit: int
    ) -> Sequence[RecentChange]:
        """Return the newest ticket changes of the organization, newest first.

        Only the projects in `project_ids` are read. `hidden` lists projects with a side that is
        turned off there. A new place in a column is left out, because it says nothing about the
        work.
        """
        rows = self._connection.execute(
            select(history_table, tickets_table.c.number, tickets_table.c.title)
            .join(tickets_table, tickets_table.c.id == history_table.c.ticket_id)
            .where(history_table.c.organization_id == self._organization_id)
            .where(history_table.c.kind != ChangeKind.REORDERED)
            .where(tickets_table.c.project_id.in_(project_ids))
            .where(tuple_(tickets_table.c.project_id, tickets_table.c.side).not_in(hidden))
            .order_by(history_table.c.id.desc())
            .limit(limit)
        )
        return [
            RecentChange(
                id=row.ticket_id,
                project_id=row.project_id,
                number=row.number,
                title=row.title,
                text=row.text,
                at=row.at,
            )
            for row in rows
        ]

    def of_ticket(self, ticket_id: str) -> Sequence[HistoryLine]:
        """Return the newest lines of one ticket, newest first."""
        rows = self._connection.execute(
            select(history_table)
            .where(history_table.c.organization_id == self._organization_id)
            .where(history_table.c.ticket_id == ticket_id)
            .order_by(history_table.c.id.desc())
            .limit(LONGEST_ANSWER)
        )
        return [
            HistoryLine(
                at=row.at,
                person_id=row.person_id,
                kind=ChangeKind(row.kind),
                text=row.text,
                changes=tuple(FieldChange(**change) for change in row.changes),
            )
            for row in rows
        ]
