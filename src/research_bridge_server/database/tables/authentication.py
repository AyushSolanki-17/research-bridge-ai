"""The tables of authentication, as the newest migration leaves them."""

from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    Table,
    Text,
    UniqueConstraint,
)

from research_bridge_server.database.tables.metadata import metadata

sessions_table = Table(
    "sessions",
    metadata,
    Column("id", Text, primary_key=True),
    Column("person_id", Text, nullable=False),
    Column("token_hash", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("last_seen_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["person_id"], ["people.id"], name="sessions_person_id_fkey", ondelete="CASCADE"
    ),
    UniqueConstraint("token_hash", name="sessions_token_hash_unique"),
    Index("sessions_by_person", "person_id"),
)

password_resets_table = Table(
    "password_resets",
    metadata,
    Column("id", Text, primary_key=True),
    Column("person_id", Text, nullable=False),
    Column("token_hash", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("used_at", DateTime(timezone=True)),
    ForeignKeyConstraint(
        ["person_id"], ["people.id"], name="password_resets_person_id_fkey", ondelete="CASCADE"
    ),
    UniqueConstraint("token_hash", name="password_resets_token_hash_unique"),
    Index("password_resets_by_person", "person_id"),
)

login_failures_table = Table(
    "login_failures",
    metadata,
    Column("id", BigInteger, Identity(always=True), primary_key=True),
    Column("client_ip", Text, nullable=False),
    Column("email_key", Text, nullable=False),
    Column("failed_at", DateTime(timezone=True), nullable=False),
    Index("login_failures_by_email", "email_key", "failed_at"),
    Index("login_failures_by_ip", "client_ip", "failed_at"),
)

setup_state_table = Table(
    "setup_state",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("code_hash", Text, nullable=False),
    Column("used_at", DateTime(timezone=True)),
)
