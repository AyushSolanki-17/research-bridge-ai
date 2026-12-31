"""The tables of change history, as the newest migration leaves them."""

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    ForeignKeyConstraint,
    Identity,
    Index,
    Table,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB

from research_bridge_server.database.tables.metadata import metadata

ticket_history_table = Table(
    "ticket_history",
    metadata,
    Column("id", BigInteger, Identity(always=True), primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("ticket_id", Text),
    Column("sprint_id", Text),
    Column("at", DateTime(timezone=True), nullable=False),
    Column("person_id", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("text", Text, nullable=False),
    Column("changes", JSONB, nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="ticket_history_organization_id_project_id_fkey",
    ),
    ForeignKeyConstraint(["sprint_id"], ["sprints.id"], name="ticket_history_sprint_id_fkey"),
    ForeignKeyConstraint(["ticket_id"], ["tickets.id"], name="ticket_history_ticket_id_fkey"),
    Index("ticket_history_by_organization", "organization_id", "id"),
    Index("ticket_history_by_ticket", "ticket_id", "id"),
)
