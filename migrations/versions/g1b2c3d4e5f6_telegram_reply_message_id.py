"""add telegram_message_id and reply_to_message_id to notification_deliveries

Revision ID: g1b2c3d4e5f6
Revises: f6a7b8c9d0e1
Create Date: 2026-11-24 22:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "g1b2c3d4e5f6"
down_revision: str | Sequence[str] | None = "f6a7b8c9d0e1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "notification_deliveries",
        sa.Column("telegram_message_id", sa.BigInteger(), nullable=True),
    )
    op.add_column(
        "notification_deliveries",
        sa.Column("reply_to_message_id", sa.BigInteger(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("notification_deliveries", "reply_to_message_id")
    op.drop_column("notification_deliveries", "telegram_message_id")
