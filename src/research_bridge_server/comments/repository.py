"""Reads and writes comments."""

from sqlalchemy import Connection, insert, select

from research_bridge_server.comments.models import TicketComment
from research_bridge_server.database.tables.comments import ticket_comments_table


class CommentRepository:
    """Organization-scoped storage for ticket comments."""

    def __init__(self, connection: Connection, organization_id: str) -> None:
        self._conn = connection
        self._org = organization_id

    def add(self, comment: TicketComment) -> None:
        """Save a new comment."""
        self._conn.execute(
            insert(ticket_comments_table).values(
                id=comment.id,
                organization_id=self._org,
                project_id=comment.project_id,
                ticket_id=comment.ticket_id,
                author_id=comment.author_id,
                text=comment.text,
                kind=comment.kind,
                created_at=comment.created_at,
            )
        )

    def list_for_ticket(self, ticket_id: str) -> list[TicketComment]:
        """Return comments for one ticket, newest first."""
        rows = (
            self._conn.execute(
                select(ticket_comments_table)
                .where(
                    ticket_comments_table.c.organization_id == self._org,
                    ticket_comments_table.c.ticket_id == ticket_id,
                )
                .order_by(
                    ticket_comments_table.c.created_at.desc(), ticket_comments_table.c.id.desc()
                )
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
