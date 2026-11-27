"""Add database performance indexes for dashboard and pipeline queries.

Revision ID: i2d3e4f5a6b7
Revises: h1c2d3e4f5a6
"""

from collections.abc import Sequence

from alembic import op

revision: str = "i2d3e4f5a6b7"
down_revision: str | Sequence[str] | None = "h1c2d3e4f5a6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEXES: tuple[tuple[str, str, list[str]], ...] = (
    ("ix_signals_status_generated", "signals", ["status", "generated_at"]),
    ("ix_signal_analyses_signal_id", "signal_analyses", ["signal_id"]),
    ("ix_risk_assessments_signal_id", "risk_assessments", ["signal_id"]),
    ("ix_trade_exits_trade_id", "trade_exits", ["performance_trade_id"]),
    ("ix_performance_trades_signal_id", "performance_trades", ["signal_id"]),
    (
        "ix_performance_trades_outcome_status",
        "performance_trades",
        ["outcome", "status"],
    ),
    (
        "ix_notification_deliveries_lookup",
        "notification_deliveries",
        ["signal_id", "event_type", "chat_id"],
    ),
)


def upgrade() -> None:
    """Create performance indexes idempotently."""
    for index_name, table_name, columns in _INDEXES:
        op.create_index(
            index_name,
            table_name,
            columns,
            unique=False,
            if_not_exists=True,
        )


def downgrade() -> None:
    """Drop performance indexes."""
    for index_name, table_name, _columns in reversed(_INDEXES):
        op.drop_index(index_name, table_name=table_name, if_exists=True)
