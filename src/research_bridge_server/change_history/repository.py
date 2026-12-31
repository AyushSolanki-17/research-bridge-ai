"""Reads and adds lines of history. PostgreSQL refuses to change one."""

from collections.abc import Sequence

from sqlalchemy import Connection, insert, select, tuple_

from research_bridge_server.change_history.models import (
    ChangeKind,
    FieldChange,
    HistoryLine,
    RecentChange,
)
from research_bridge_server.database.tables.change_history import ticket_history_table
from research_bridge_server.database.tables.tickets import tickets_table

LONGEST_ANSWER = 200
"""The newest lines that one ticket shows."""


class HistoryRepository:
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
            insert(ticket_history_table).values(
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
        self, project_ids: Sequence[str], hidden: Sequence[tuple[str, str]], limit: int
    ) -> Sequence[RecentChange]:
        """Return the newest ticket changes of the organization, newest first.

        Only the projects in `project_ids` are read. `hidden` lists projects with a side that is
        turned off there. A new place in a column is left out, because it says nothing about the
        work.
        """
        rows = self._connection.execute(
            select(ticket_history_table, tickets_table.c.number, tickets_table.c.title)
            .join(tickets_table, tickets_table.c.id == ticket_history_table.c.ticket_id)
            .where(ticket_history_table.c.organization_id == self._organization_id)
            .where(ticket_history_table.c.kind != ChangeKind.REORDERED)
            .where(tickets_table.c.project_id.in_(project_ids))
            .where(tuple_(tickets_table.c.project_id, tickets_table.c.side).not_in(hidden))
            .order_by(ticket_history_table.c.id.desc())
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
            select(ticket_history_table)
            .where(ticket_history_table.c.organization_id == self._organization_id)
            .where(ticket_history_table.c.ticket_id == ticket_id)
            .order_by(ticket_history_table.c.id.desc())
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
