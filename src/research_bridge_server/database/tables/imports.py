"""The tables of import previews and imported item source keys."""

from sqlalchemy import (
    Column,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    Table,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

from research_bridge_server.database.tables.metadata import metadata

import_previews_table = Table(
    "import_previews",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("source", Text, nullable=False),
    Column("milestone_mode", Text, nullable=False, server_default=text("'none'")),
    Column("preview", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("snapshot_ticket_count", Integer, nullable=False, server_default=text("0")),
    Column("status", Text, nullable=False, server_default=text("'pending'")),
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="import_previews_organization_id_project_id_fkey",
    ),
    Index("import_previews_by_project", "organization_id", "project_id"),
)

imported_items_table = Table(
    "imported_items",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("source_key", Text, nullable=False),
    Column("ticket_id", Text, nullable=False),
    Column("source_hash", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="imported_items_organization_id_project_id_fkey",
    ),
    UniqueConstraint("project_id", "source_key", name="imported_items_project_source_key"),
    Index("imported_items_by_project", "organization_id", "project_id"),
)
