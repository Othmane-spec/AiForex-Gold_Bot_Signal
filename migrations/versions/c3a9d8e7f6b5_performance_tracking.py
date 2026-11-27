"""add auditable actual and simulated performance tracking"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c3a9d8e7f6b5"
down_revision: str | Sequence[str] | None = "ab12cd34ef56"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json():
    return sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.add_column("signals", sa.Column("take_profit_1", sa.Numeric(24, 10)))
    op.add_column("signals", sa.Column("take_profit_2", sa.Numeric(24, 10)))
    op.add_column("signals", sa.Column("take_profit_3", sa.Numeric(24, 10)))
    op.add_column("signals", sa.Column("trading_session", sa.String(32)))
    op.add_column("signals", sa.Column("strategy_name", sa.String(64)))
    op.add_column(
        "signals",
        sa.Column("performance_metadata", _json(), nullable=False, server_default="{}"),
    )
    op.create_table(
        "performance_trades",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("signal_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=True),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("entry_price", sa.Numeric(24, 10)),
        sa.Column("realized_pnl", sa.Numeric(24, 10)),
        sa.Column("realized_r", sa.Numeric(24, 10)),
        sa.Column("opened_at", sa.DateTime(timezone=True)),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("metadata", _json(), nullable=False),
        sa.ForeignKeyConstraint(["signal_id"], ["signals.id"]),
        sa.ForeignKeyConstraint(["execution_id"], ["user_executions.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "signal_id", "source", name="uq_performance_trade_signal_source"
        ),
    )
    op.create_index(
        "ix_performance_trades_closed_at", "performance_trades", ["closed_at"]
    )
    op.create_table(
        "trade_exits",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("performance_trade_id", sa.Uuid(), nullable=False),
        sa.Column("target", sa.String(8), nullable=False),
        sa.Column("price", sa.Numeric(24, 10), nullable=False),
        sa.Column("allocation", sa.Numeric(8, 6), nullable=False),
        sa.Column("realized_r", sa.Numeric(24, 10), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.ForeignKeyConstraint(["performance_trade_id"], ["performance_trades.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "performance_trade_id", "target", name="uq_trade_exits_target"
        ),
    )


def downgrade() -> None:
    op.drop_table("trade_exits")
    op.drop_index("ix_performance_trades_closed_at", table_name="performance_trades")
    op.drop_table("performance_trades")
    for column in (
        "performance_metadata",
        "strategy_name",
        "trading_session",
        "take_profit_3",
        "take_profit_2",
        "take_profit_1",
    ):
        op.drop_column("signals", column)
