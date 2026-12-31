"""The tables of invitations, as the newest migration leaves them."""

from sqlalchemy import Column, DateTime, ForeignKeyConstraint, Index, Table, Text, UniqueConstraint

from research_bridge_server.database.tables.metadata import metadata

invitations_table = Table(
    "invitations",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("role", Text, nullable=False),
    Column("token_hash", Text, nullable=False),
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("used_at", DateTime(timezone=True)),
    Column("cancelled_at", DateTime(timezone=True)),
    ForeignKeyConstraint(["created_by"], ["people.id"], name="invitations_created_by_fkey"),
    UniqueConstraint("token_hash", name="invitations_token_hash_unique"),
    Index("invitations_by_organization", "organization_id", "created_at"),
)
