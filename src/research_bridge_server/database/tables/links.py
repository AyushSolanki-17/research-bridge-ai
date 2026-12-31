"""The tables of links, as the newest migration leaves them."""

from sqlalchemy import Column, DateTime, ForeignKeyConstraint, Index, Table, Text, UniqueConstraint

from research_bridge_server.database.tables.metadata import metadata

links_table = Table(
    "links",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("from_kind", Text, nullable=False),
    Column("from_id", Text, nullable=False),
    Column("to_kind", Text, nullable=False),
    Column("to_id", Text, nullable=False),
    Column("meaning", Text, nullable=False),
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="links_organization_id_project_id_fkey",
    ),
    UniqueConstraint(
        "project_id", "from_kind", "from_id", "to_kind", "to_id", name="links_unique_pair"
    ),
    Index("links_by_from", "organization_id", "from_kind", "from_id"),
    Index("links_by_project", "organization_id", "project_id"),
    Index("links_by_to", "organization_id", "to_kind", "to_id"),
)
