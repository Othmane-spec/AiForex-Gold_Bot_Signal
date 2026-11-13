"""Add audit retention index and Supabase RLS policies.

Revision ID: 9f2d1e4a6b7c
Revises: de1c5cabbcea
"""

from collections.abc import Sequence

from alembic import op

revision: str = "9f2d1e4a6b7c"
down_revision: str | Sequence[str] | None = "de1c5cabbcea"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLES = (
    "symbols",
    "market_candles",
    "market_indicators",
    "market_sessions",
    "strategies",
    "signals",
    "signal_analyses",
    "risk_assessments",
    "user_executions",
    "trade_outcomes",
    "ai_model_runs",
    "learning_datasets",
    "backtest_runs",
    "system_events",
)


def upgrade() -> None:
    op.create_index(
        "ix_system_events_occurred_at",
        "system_events",
        ["occurred_at"],
        unique=False,
    )
    for table in _TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_authenticated_read ON {table} "
            "FOR SELECT TO authenticated USING (true)"
        )
        op.execute(
            f"CREATE POLICY {table}_service_write ON {table} "
            "FOR ALL TO service_role USING (true) WITH CHECK (true)"
        )


def downgrade() -> None:
    for table in reversed(_TABLES):
        op.execute(f"DROP POLICY IF EXISTS {table}_service_write ON {table}")
        op.execute(f"DROP POLICY IF EXISTS {table}_authenticated_read ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.drop_index("ix_system_events_occurred_at", table_name="system_events")
