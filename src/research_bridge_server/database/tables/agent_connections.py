"""The tables of agent connections, as the newest migration leaves them."""

from sqlalchemy import Column, DateTime, Index, Table, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB

from research_bridge_server.database.tables.metadata import metadata

agent_connections_table = Table(
    "agent_connections",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("token_hash", Text, nullable=False),
    Column("project_ids", JSONB, nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("revoked_at", DateTime(timezone=True)),
    Column("last_seen_at", DateTime(timezone=True)),
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    UniqueConstraint("token_hash", name="agent_connections_token_hash_key"),
    Index("agent_connections_by_org", "organization_id", "created_at"),
)
