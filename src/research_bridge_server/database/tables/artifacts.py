"""The tables of artifacts and their versions."""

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

artifacts_table = Table(
    "artifacts",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("project_id", Text, nullable=False),
    Column("name", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("lives_in", Text, nullable=False),
    Column("address", Text, nullable=False, server_default=text("''")),
    Column("made_by", Text, nullable=False),
    Column("state", Text, nullable=False),
    Column("current_version", Integer, nullable=False),
    Column("last_seen_commit", Text),
    Column("described_paths", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("links", JSONB, nullable=False, server_default=text("'{}'::jsonb")),
    Column("missing_parts", JSONB, nullable=False, server_default=text("'[]'::jsonb")),
    Column("replaced_by_id", Text),
    Column("replaces_id", Text),
    Column("review_comment", Text, nullable=False, server_default=text("''")),
    Column("created_by", Text, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "project_id"],
        ["projects.organization_id", "projects.id"],
        name="artifacts_organization_id_project_id_fkey",
    ),
    UniqueConstraint("organization_id", "id", name="artifacts_organization_id_id_key"),
    Index("artifacts_by_project", "organization_id", "project_id"),
)

artifact_versions_table = Table(
    "artifact_versions",
    metadata,
    Column("id", Text, primary_key=True),
    Column("organization_id", Text, nullable=False),
    Column("artifact_id", Text, nullable=False),
    Column("number", Integer, nullable=False),
    Column("content_hash", Text),
    Column("content_type", Text, nullable=False, server_default=text("'text/markdown'")),
    Column("filename", Text, nullable=False, server_default=text("''")),
    Column("size_bytes", Integer, nullable=False, server_default=text("0")),
    Column("commit_sha", Text),
    Column("made_by", Text, nullable=False),
    Column("note", Text, nullable=False, server_default=text("''")),
    Column("created_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["organization_id", "artifact_id"],
        ["artifacts.organization_id", "artifacts.id"],
        name="artifact_versions_artifact_fkey",
        ondelete="CASCADE",
    ),
    UniqueConstraint("artifact_id", "number", name="artifact_versions_artifact_number_key"),
    Index("artifact_versions_by_artifact", "organization_id", "artifact_id"),
)
