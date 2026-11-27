"""add economic news and fundamentals tables

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-11-22 22:05:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "e5f6a7b8c9d0"
down_revision: str | Sequence[str] | None = "d4e5f6a7b8c9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. economic_events
    op.create_table(
        "economic_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("event_key", sa.String(length=128), nullable=False),
        sa.Column("title", sa.String(length=256), nullable=False),
        sa.Column("country", sa.String(length=8), server_default="USD", nullable=False),
        sa.Column(
            "currency", sa.String(length=8), server_default="USD", nullable=False
        ),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("impact_level", sa.String(length=16), nullable=False),
        sa.Column("previous_value", sa.Numeric(precision=24, scale=10), nullable=True),
        sa.Column("previous_raw", sa.String(length=64), nullable=True),
        sa.Column("forecast_value", sa.Numeric(precision=24, scale=10), nullable=True),
        sa.Column("forecast_raw", sa.String(length=64), nullable=True),
        sa.Column("actual_value", sa.Numeric(precision=24, scale=10), nullable=True),
        sa.Column("actual_raw", sa.String(length=64), nullable=True),
        sa.Column(
            "status", sa.String(length=32), server_default="SCHEDULED", nullable=False
        ),
        sa.Column(
            "source",
            sa.String(length=64),
            server_default="FOREX_FACTORY",
            nullable=False,
        ),
        sa.Column(
            "raw_payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_key", name="uq_economic_events_key"),
    )
    op.create_index(
        "ix_economic_events_scheduled",
        "economic_events",
        ["scheduled_at"],
        unique=False,
    )
    op.create_index(
        "ix_economic_events_impact", "economic_events", ["impact_level"], unique=False
    )
    op.create_index(
        "ix_economic_events_currency", "economic_events", ["currency"], unique=False
    )

    # 2. news_impact_analysis
    op.create_table(
        "news_impact_analysis",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("event_id", sa.UUID(), nullable=False),
        sa.Column("analyzed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "surprise_magnitude", sa.Numeric(precision=24, scale=10), nullable=True
        ),
        sa.Column("fed_policy_impact", sa.String(length=32), nullable=False),
        sa.Column("gold_bias", sa.String(length=32), nullable=False),
        sa.Column("fundamental_score", sa.Integer(), nullable=False),
        sa.Column("confidence_score", sa.Integer(), nullable=False),
        sa.Column("narrative", sa.Text(), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(["event_id"], ["economic_events.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_news_impact_event_id", "news_impact_analysis", ["event_id"], unique=False
    )
    op.create_index(
        "ix_news_impact_analyzed_at",
        "news_impact_analysis",
        ["analyzed_at"],
        unique=False,
    )

    # 3. gold_fundamental_sentiment
    op.create_table(
        "gold_fundamental_sentiment",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("calculated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("current_bias", sa.String(length=32), nullable=False),
        sa.Column("net_score", sa.Integer(), nullable=False),
        sa.Column(
            "real_yield_factor", sa.Numeric(precision=24, scale=10), nullable=True
        ),
        sa.Column(
            "dxy_momentum_factor", sa.Numeric(precision=24, scale=10), nullable=True
        ),
        sa.Column("regime", sa.String(length=64), nullable=False),
        sa.Column("metadata", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_gold_fundamental_calculated_at",
        "gold_fundamental_sentiment",
        ["calculated_at"],
        unique=False,
    )

    # 4. news_trading_restrictions
    op.create_table(
        "news_trading_restrictions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("event_id", sa.UUID(), nullable=True),
        sa.Column("blackout_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("blackout_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("actual_resumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("restriction_status", sa.String(length=32), nullable=False),
        sa.Column(
            "extended_for_stability",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("exit_spread", sa.Numeric(precision=24, scale=10), nullable=True),
        sa.Column("exit_atr_ratio", sa.Numeric(precision=24, scale=10), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["event_id"], ["economic_events.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_news_restrictions_status",
        "news_trading_restrictions",
        ["restriction_status"],
        unique=False,
    )
    op.create_index(
        "ix_news_restrictions_window",
        "news_trading_restrictions",
        ["blackout_start", "blackout_end"],
        unique=False,
    )

    # 5. news_signal_correlation
    op.create_table(
        "news_signal_correlation",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("signal_id", sa.UUID(), nullable=False),
        sa.Column("impact_analysis_id", sa.UUID(), nullable=True),
        sa.Column("sentiment_id", sa.UUID(), nullable=True),
        sa.Column("technical_score", sa.Integer(), nullable=False),
        sa.Column("fundamental_score", sa.Integer(), nullable=False),
        sa.Column("news_risk_score", sa.Integer(), nullable=False),
        sa.Column("alignment_status", sa.String(length=32), nullable=False),
        sa.Column("decision_override", sa.String(length=32), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["signal_id"], ["signals.id"]),
        sa.ForeignKeyConstraint(["impact_analysis_id"], ["news_impact_analysis.id"]),
        sa.ForeignKeyConstraint(["sentiment_id"], ["gold_fundamental_sentiment.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("signal_id", name="uq_news_signal_correlation_signal"),
    )
    op.create_index(
        "ix_news_signal_alignment",
        "news_signal_correlation",
        ["alignment_status"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_table("news_signal_correlation")
    op.drop_table("news_trading_restrictions")
    op.drop_table("gold_fundamental_sentiment")
    op.drop_table("news_impact_analysis")
    op.drop_table("economic_events")
