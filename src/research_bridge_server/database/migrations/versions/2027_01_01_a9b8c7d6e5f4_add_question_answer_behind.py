"""add answer_behind to research questions."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "a9b8c7d6e5f4"
down_revision: str | Sequence[str] | None = "f6a7b8c9d0e1"


def upgrade() -> None:
    """Store the record IDs behind a research question's answer."""
    op.add_column(
        "questions",
        sa.Column(
            "answer_behind",
            JSONB,
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )


def downgrade() -> None:
    """Remove answer_behind from research questions."""
    op.drop_column("questions", "answer_behind")
