"""add telegram notification preferences and delivery log

Revision ID: f6a7b8c9d0e1
Revises: e5f6a7b8c9d0
Create Date: 2026-11-24 21:15:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f6a7b8c9d0e1"
down_revision: str | Sequence[str] | None = "e5f6a7b8c9d0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "notification_preferences",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column(
            "singleton_key",
            sa.String(length=32),
            server_default="default",
            nullable=False,
        ),
        sa.Column(
            "enable_new_signal",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "enable_trade_live",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "enable_trade_progress",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "enable_trade_completed",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "enable_daily_report",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "enable_weekly_report",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column(
            "daily_report_time",
            sa.String(length=5),
            server_default="22:00",
            nullable=False,
        ),
        sa.Column(
            "weekly_report_day",
            sa.String(length=16),
            server_default="FRIDAY",
            nullable=False,
        ),
        sa.Column(
            "weekly_report_time",
            sa.String(length=5),
            server_default="22:05",
            nullable=False,
        ),
        sa.Column(
            "timezone",
            sa.String(length=64),
            server_default="Africa/Casablanca",
            nullable=False,
        ),
        sa.Column("language", sa.String(length=8), server_default="en", nullable=False),
        sa.Column("logo_path", sa.String(length=256), nullable=True),
        sa.Column(
            "brand_name",
            sa.String(length=128),
            server_default="XAUUSD Gold Signal Engine",
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("singleton_key"),
    )

    op.create_table(
        "notification_deliveries",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("event_key", sa.String(length=192), nullable=False),
        sa.Column("event_type", sa.String(length=48), nullable=False),
        sa.Column("signal_id", sa.UUID(), nullable=True),
        sa.Column("chat_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("payload_preview", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["signal_id"], ["signals.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("event_key", name="uq_notification_deliveries_event_key"),
    )
    op.create_index(
        "ix_notification_deliveries_status",
        "notification_deliveries",
        ["status"],
        unique=False,
    )
    op.create_index(
        "ix_notification_deliveries_event_type",
        "notification_deliveries",
        ["event_type"],
        unique=False,
    )
    op.create_index(
        "ix_notification_deliveries_created_at",
        "notification_deliveries",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        "ix_notification_deliveries_signal_id",
        "notification_deliveries",
        ["signal_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_notification_deliveries_signal_id", table_name="notification_deliveries"
    )
    op.drop_index(
        "ix_notification_deliveries_created_at", table_name="notification_deliveries"
    )
    op.drop_index(
        "ix_notification_deliveries_event_type", table_name="notification_deliveries"
    )
    op.drop_index(
        "ix_notification_deliveries_status", table_name="notification_deliveries"
    )
    op.drop_table("notification_deliveries")
    op.drop_table("notification_preferences")
