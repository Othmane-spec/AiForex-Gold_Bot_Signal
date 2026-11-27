"""add broker ticket to performance trades"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d4e5f6a7b8c9"
down_revision: str | Sequence[str] | None = "c3a9d8e7f6b5"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("performance_trades", sa.Column("broker_ticket", sa.String(64)))
    op.create_unique_constraint(
        "uq_performance_trades_broker_ticket",
        "performance_trades",
        ["broker_ticket"],
    )


def downgrade() -> None:
    op.drop_constraint(
        "uq_performance_trades_broker_ticket", "performance_trades", type_="unique"
    )
    op.drop_column("performance_trades", "broker_ticket")
