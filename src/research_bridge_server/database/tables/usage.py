"""The table of optional time, token and cost reports for tickets."""

from sqlalchemy import (
    Column,
    DateTime,
    Double,
    ForeignKeyConstraint,
    Index,
    Integer,
    Table,
    Text,
)

from research_bridge_server.database.tables.metadata import metadata

usage_reports_table = Table(
    "usage_reports",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("ticket_id", Text, nullable=False),
    Column("agent_name", Text, nullable=False),
    Column("agent_model", Text, nullable=False),
    Column("billing_kind", Text, nullable=False),
    Column("minutes", Double),
    Column("tokens_in", Integer),
    Column("tokens_out", Integer),
    Column("cost_amount", Double),
    Column("cost_currency", Text),
    Column("reported_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="usage_reports_organization_id_project_id_fkey",
    ),
    ForeignKeyConstraint(
        ["project_id", "ticket_id"],
        ["tickets.project_id", "tickets.id"],
        name="usage_reports_ticket_fkey",
    ),
    Index("usage_reports_by_ticket", "organization_id", "ticket_id"),
    Index("usage_reports_by_project", "organization_id", "project_id", "reported_at"),
)
