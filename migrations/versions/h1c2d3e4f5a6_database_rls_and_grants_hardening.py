"""Harden Supabase RLS policies, role grants, and actor data isolation.

Revision ID: h1c2d3e4f5a6
Revises: g1b2c3d4e5f6
"""

from collections.abc import Sequence

from alembic import op

revision: str = "h1c2d3e4f5a6"
down_revision: str | Sequence[str] | None = "g1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NEW_RLS_MARKET_AND_ANALYTICS_TABLES = (
    "economic_events",
    "gold_fundamental_sentiment",
    "news_impact_analysis",
    "news_signal_correlation",
    "news_trading_restrictions",
    "performance_trades",
    "trade_exits",
)

_INTERNAL_ONLY_TABLES = (
    "alembic_version",
    "notification_deliveries",
    "notification_preferences",
    "system_events",
    "ai_model_runs",
)

_USER_ISOLATED_TABLES = (
    "user_executions",
    "trade_outcomes",
)


def upgrade() -> None:
    # 1. Enable RLS on all remaining tables in public schema
    for table in (*_NEW_RLS_MARKET_AND_ANALYTICS_TABLES, *_INTERNAL_ONLY_TABLES):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")

    # 2. Revoke all direct privileges from anon and PUBLIC across public schema
    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon, PUBLIC")
    op.execute(
        "REVOKE INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER "
        "ON ALL TABLES IN SCHEMA public FROM authenticated"
    )

    # 3. Revoke even SELECT on internal backend/operational tables from authenticated
    for table in _INTERNAL_ONLY_TABLES:
        op.execute(f"REVOKE SELECT ON {table} FROM authenticated")
        op.execute(f"DROP POLICY IF EXISTS {table}_authenticated_read ON {table}")
        op.execute(f"DROP POLICY IF EXISTS {table}_service_write ON {table}")
        op.execute(
            f"CREATE POLICY {table}_service_write ON {table} "
            "FOR ALL TO service_role USING (true) WITH CHECK (true)"
        )

    # 4. Add read-only authenticated + full service_role policies for market/analytics tables
    for table in _NEW_RLS_MARKET_AND_ANALYTICS_TABLES:
        op.execute(f"DROP POLICY IF EXISTS {table}_authenticated_read ON {table}")
        op.execute(f"DROP POLICY IF EXISTS {table}_service_write ON {table}")
        op.execute(
            f"CREATE POLICY {table}_authenticated_read ON {table} "
            "FOR SELECT TO authenticated USING (true)"
        )
        op.execute(
            f"CREATE POLICY {table}_service_write ON {table} "
            "FOR ALL TO service_role USING (true) WITH CHECK (true)"
        )

    # 5. Enforce strict actor_id isolation on user_executions and trade_outcomes
    for table in _USER_ISOLATED_TABLES:
        op.execute(f"DROP POLICY IF EXISTS {table}_authenticated_read ON {table}")
        op.execute(f"DROP POLICY IF EXISTS {table}_actor_isolated_read ON {table}")
        op.execute(
            f"CREATE POLICY {table}_actor_isolated_read ON {table} "
            "FOR SELECT TO authenticated "
            "USING (actor_id = COALESCE(current_setting('request.jwt.claim.sub', true), ''))"
        )


def downgrade() -> None:
    for table in _USER_ISOLATED_TABLES:
        op.execute(f"DROP POLICY IF EXISTS {table}_actor_isolated_read ON {table}")
        op.execute(
            f"CREATE POLICY {table}_authenticated_read ON {table} "
            "FOR SELECT TO authenticated USING (true)"
        )

    for table in reversed(_NEW_RLS_MARKET_AND_ANALYTICS_TABLES):
        op.execute(f"DROP POLICY IF EXISTS {table}_service_write ON {table}")
        op.execute(f"DROP POLICY IF EXISTS {table}_authenticated_read ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")

    for table in reversed(_INTERNAL_ONLY_TABLES):
        op.execute(f"DROP POLICY IF EXISTS {table}_service_write ON {table}")
        if table in {"system_events", "ai_model_runs"}:
            op.execute(
                f"CREATE POLICY {table}_authenticated_read ON {table} "
                "FOR SELECT TO authenticated USING (true)"
            )
            op.execute(
                f"CREATE POLICY {table}_service_write ON {table} "
                "FOR ALL TO service_role USING (true) WITH CHECK (true)"
            )
        else:
            op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
