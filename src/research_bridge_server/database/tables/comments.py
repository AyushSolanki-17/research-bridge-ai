"""The tables of comments, as the newest migration leaves them."""

from sqlalchemy import Column, DateTime, ForeignKeyConstraint, Index, Table, Text, text

from research_bridge_server.database.tables.metadata import metadata

ticket_comments_table = Table(
    "ticket_comments",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("ticket_id", Text, nullable=False),
    Column("author_id", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("kind", Text, nullable=False, server_default=text("'comment'::text")),
    Column("created_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="ticket_comments_organization_id_project_id_fkey",
    ),
    ForeignKeyConstraint(
        ["project_id", "ticket_id"],
        ["tickets.project_id", "tickets.id"],
        name="ticket_comments_project_id_ticket_id_fkey",
    ),
    Index("ticket_comments_by_ticket", "organization_id", "ticket_id", "created_at"),
)
