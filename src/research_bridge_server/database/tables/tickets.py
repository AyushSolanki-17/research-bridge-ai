"""The tables of tickets, as the newest migration leaves them."""

from sqlalchemy import (
    ARRAY,
    Column,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Table,
    Text,
    UniqueConstraint,
)

from research_bridge_server.database.tables.metadata import metadata

tickets_table = Table(
    "tickets",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("number", Integer, nullable=False),
    Column("title", Text, nullable=False),
    Column("description", Text, nullable=False),
    Column("side", Text, nullable=False),
    Column("checks", ARRAY(Text), nullable=False),
    Column("priority", Text, nullable=False),
    Column("reason", Text, nullable=False),
    Column("parent_id", Text),
    Column("sprint_id", Text),
    Column("state", Text, nullable=False),
    Column("state_since", DateTime(timezone=True), nullable=False),
    Column("block_note", Text),
    Column("blocked_since", DateTime(timezone=True)),
    Column("position", Integer, nullable=False),
    Column("version", Integer, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("created_by", Text, nullable=False),
    Column("epic_id", Text),
    ForeignKeyConstraint(
        ["project_id", "epic_id"],
        ["epics.project_id", "epics.id"],
        name="tickets_epic_same_project",
        ondelete="SET NULL",
    ),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="tickets_organization_id_project_id_fkey",
    ),
    UniqueConstraint("project_id", "id", name="tickets_project_id_id_key"),
    UniqueConstraint("project_id", "number", name="tickets_project_id_number_key"),
    ForeignKeyConstraint(
        ["project_id", "parent_id"],
        ["tickets.project_id", "tickets.id"],
        name="tickets_project_id_parent_id_fkey",
    ),
    ForeignKeyConstraint(
        ["project_id", "sprint_id"],
        ["sprints.project_id", "sprints.id"],
        name="tickets_project_id_sprint_id_fkey",
    ),
    Index("tickets_by_project", "organization_id", "project_id"),
)

ticket_needs_table = Table(
    "ticket_needs",
    metadata,
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("ticket_id", Text, primary_key=True),
    Column("needed_id", Text, primary_key=True),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="ticket_needs_organization_id_project_id_fkey",
    ),
    ForeignKeyConstraint(
        ["project_id", "needed_id"],
        ["tickets.project_id", "tickets.id"],
        name="ticket_needs_project_id_needed_id_fkey",
    ),
    ForeignKeyConstraint(
        ["project_id", "ticket_id"],
        ["tickets.project_id", "tickets.id"],
        name="ticket_needs_project_id_ticket_id_fkey",
    ),
    Index("ticket_needs_by_project", "organization_id", "project_id"),
)
