"""Storage for person comments and review notes on tickets."""

from dataclasses import dataclass
from datetime import datetime
from uuid import uuid4

from sqlalchemy import Column, Connection, DateTime, MetaData, Table, Text, insert, select

_METADATA = MetaData()

COMMENTS = Table(
    "ticket_comments",
    _METADATA,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("ticket_id", Text, nullable=False),
    Column("author_id", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)


@dataclass(frozen=True, slots=True)
class TicketComment:
    """One comment or review note on a ticket."""

    id: str
    project_id: str
    ticket_id: str
    author_id: str
    text: str
    kind: str
    created_at: datetime


class CommentStore:
    """Organization-scoped storage for ticket comments."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._conn = connection
        self._org = organization_id

    def add(
        self,
        *,
        project_id: str,
        ticket_id: str,
        author_id: str,
        text: str,
        now: datetime,
        kind: str = "comment",
    ) -> TicketComment:
        """Save a new comment on a ticket."""
        item = TicketComment(
            id=str(uuid4()),
            project_id=project_id,
            ticket_id=ticket_id,
            author_id=author_id,
            text=text,
            kind=kind,
            created_at=now,
        )
        self._conn.execute(
            insert(COMMENTS).values(
                id=item.id,
                organization_id=self._org,
                project_id=item.project_id,
                ticket_id=item.ticket_id,
                author_id=item.author_id,
                text=item.text,
                kind=item.kind,
                created_at=item.created_at,
            )
        )
        return item

    def list_for_ticket(self, ticket_id: str) -> list[TicketComment]:
        """Return comments for one ticket, newest first."""
        rows = (
            self._conn.execute(
                select(COMMENTS)
                .where(
                    COMMENTS.c.organization_id == self._org,
                    COMMENTS.c.ticket_id == ticket_id,
                )
                .order_by(COMMENTS.c.created_at.desc(), COMMENTS.c.id.desc())
            )
            .mappings()
            .all()
        )
        return [
            TicketComment(
                id=str(row["id"]),
                project_id=str(row["project_id"]),
                ticket_id=str(row["ticket_id"]),
                author_id=str(row["author_id"]),
                text=str(row["text"]),
                kind=str(row["kind"]),
                created_at=row["created_at"],
            )
            for row in rows
        ]
