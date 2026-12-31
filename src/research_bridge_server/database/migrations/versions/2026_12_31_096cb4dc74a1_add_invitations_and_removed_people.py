"""add invitations and removed people."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "096cb4dc74a1"
down_revision: str | Sequence[str] | None = "00d9375e4100"


def upgrade() -> None:
    """Allow soft-removing people and add one-time 7-day invitations."""
    op.add_column("people", sa.Column("removed_at", sa.DateTime(timezone=True)))

    op.create_table(
        "invitations",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("organization_id", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("role", sa.Text, nullable=False),
        sa.Column("token_hash", sa.Text, nullable=False),
        sa.Column("created_by", sa.Text, sa.ForeignKey("people.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("token_hash", name="invitations_token_hash_unique"),
        sa.CheckConstraint("role IN ('owner', 'member')", "invitations_role"),
    )
    op.create_index("invitations_by_organization", "invitations", ["organization_id", "created_at"])
