"""name the suggesting agent on claims and papers."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f6a7b8c9d0e1"
down_revision: str | Sequence[str] | None = "e5f6a7b8c9d0"


def upgrade() -> None:
    """Add suggested_by to the records that had no place to name the agent."""
    op.add_column("claims", sa.Column("suggested_by", sa.Text))
    op.add_column("project_papers", sa.Column("suggested_by", sa.Text))
