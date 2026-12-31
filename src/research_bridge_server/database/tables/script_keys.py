"""The tables of script keys, as the newest migration leaves them."""

from sqlalchemy import (
    Column,
    Date,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Table,
    Text,
    UniqueConstraint,
)

from research_bridge_server.database.tables.metadata import metadata

script_keys_table = Table(
    "script_key",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("key_hash", Text, nullable=False),
    Column("last_four", Text, nullable=False),
    Column("made_by", Text, nullable=False),
    Column("made_at", DateTime(timezone=True), nullable=False),
    Column("ends_on", Date, nullable=False),
    Column("last_used_at", DateTime(timezone=True)),
    Column("last_used_from", Text),
    Column("cancelled_at", DateTime(timezone=True)),
    UniqueConstraint("key_hash", name="script_key_key_hash_key"),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="script_key_organization_id_project_id_fkey",
    ),
    Index("script_key_by_project", "organization_id", "project_id", "made_at"),
)
