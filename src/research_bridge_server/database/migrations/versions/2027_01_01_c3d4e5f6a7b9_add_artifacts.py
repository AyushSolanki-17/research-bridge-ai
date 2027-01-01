"""Add artifacts and artifact_versions tables."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "c3d4e5f6a7b9"
down_revision: str | Sequence[str] | None = "b2c3d4e5f6a8"


def upgrade() -> None:
    """Create artifacts and artifact_versions tables."""
    op.create_table(
        "artifacts",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("project_id", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("kind", sa.Text, nullable=False),
        sa.Column("lives_in", sa.Text, nullable=False),
        sa.Column("address", sa.Text, nullable=False, server_default=sa.text("''")),
        sa.Column("made_by", sa.Text, nullable=False),
        sa.Column("state", sa.Text, nullable=False),
        sa.Column("current_version", sa.Integer, nullable=False),
        sa.Column("last_seen_commit", sa.Text),
        sa.Column("described_paths", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("links", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("missing_parts", JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("replaced_by_id", sa.Text),
        sa.Column("replaces_id", sa.Text),
        sa.Column("review_comment", sa.Text, nullable=False, server_default=sa.text("''")),
        sa.Column("created_by", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "project_id"],
            ["projects.organization_id", "projects.id"],
            name="artifacts_organization_id_project_id_fkey",
        ),
        sa.UniqueConstraint("organization_id", "id", name="artifacts_organization_id_id_key"),
    )
    op.create_index("artifacts_by_project", "artifacts", ["organization_id", "project_id"])
    op.create_table(
        "artifact_versions",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("artifact_id", sa.Text, nullable=False),
        sa.Column("number", sa.Integer, nullable=False),
        sa.Column("content_hash", sa.Text),
        sa.Column(
            "content_type", sa.Text, nullable=False, server_default=sa.text("'text/markdown'")
        ),
        sa.Column("filename", sa.Text, nullable=False, server_default=sa.text("''")),
        sa.Column("size_bytes", sa.Integer, nullable=False, server_default=sa.text("0")),
        sa.Column("commit_sha", sa.Text),
        sa.Column("made_by", sa.Text, nullable=False),
        sa.Column("note", sa.Text, nullable=False, server_default=sa.text("''")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "artifact_id"],
            ["artifacts.organization_id", "artifacts.id"],
            name="artifact_versions_artifact_fkey",
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint("artifact_id", "number", name="artifact_versions_artifact_number_key"),
    )
    op.create_index(
        "artifact_versions_by_artifact", "artifact_versions", ["organization_id", "artifact_id"]
    )
