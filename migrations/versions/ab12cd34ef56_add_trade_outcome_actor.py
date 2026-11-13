"""Add actor identity to manual trade outcomes.

Revision ID: ab12cd34ef56
Revises: 9f2d1e4a6b7c
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "ab12cd34ef56"
down_revision: str | Sequence[str] | None = "9f2d1e4a6b7c"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "trade_outcomes",
        sa.Column("actor_id", sa.String(length=128), nullable=True),
    )
    op.execute(
        "UPDATE trade_outcomes SET actor_id = 'migration:unknown' "
        "WHERE actor_id IS NULL"
    )
    op.alter_column("trade_outcomes", "actor_id", nullable=False)


def downgrade() -> None:
    op.drop_column("trade_outcomes", "actor_id")
