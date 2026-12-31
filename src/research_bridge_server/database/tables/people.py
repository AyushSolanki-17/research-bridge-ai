"""The tables of people, as the newest migration leaves them."""

from sqlalchemy import Column, DateTime, Index, Table, Text, UniqueConstraint

from research_bridge_server.database.tables.metadata import metadata

people_table = Table(
    "people",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("email", Text, nullable=False),
    Column("password_hash", Text, nullable=False),
    Column("role", Text, nullable=False),
    Column("joined_at", DateTime(timezone=True), nullable=False),
    Column("last_seen_at", DateTime(timezone=True)),
    Column("removed_at", DateTime(timezone=True)),
    UniqueConstraint("email", name="people_email_unique"),
    Index("people_by_organization", "organization_id"),
)
