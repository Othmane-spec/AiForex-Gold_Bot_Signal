"""SQLAlchemy models for the trading domain."""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.models.base import Base, TimestampMixin, uuid_column

Financial = Numeric(24, 10)
StructuredJSON = JSON().with_variant(JSONB, "postgresql")


class Symbol(Base, TimestampMixin):
    """Canonical instrument and its broker-specific symbol mapping."""

    __tablename__ = "symbols"

    id: Mapped[UUID] = uuid_column()
    canonical_name: Mapped[str] = mapped_column(String(32), unique=True)
    broker_symbol: Mapped[str] = mapped_column(String(64), unique=True)
    instrument_type: Mapped[str] = mapped_column(String(16))
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class MarketCandle(Base):
    """Completed or observed OHLCV candle."""

    __tablename__ = "market_candles"
    __table_args__ = (
        UniqueConstraint("symbol_id", "timeframe", "open_time"),
        Index("ix_market_candles_lookup", "symbol_id", "timeframe", "open_time"),
    )

    id: Mapped[UUID] = uuid_column()
    symbol_id: Mapped[UUID] = mapped_column(ForeignKey("symbols.id"), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    open_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    open: Mapped[Decimal] = mapped_column(Financial, nullable=False)
    high: Mapped[Decimal] = mapped_column(Financial, nullable=False)
    low: Mapped[Decimal] = mapped_column(Financial, nullable=False)
    close: Mapped[Decimal] = mapped_column(Financial, nullable=False)
    tick_volume: Mapped[int] = mapped_column(Integer, nullable=False)
    spread: Mapped[Decimal | None] = mapped_column(Financial)
    is_complete: Mapped[bool] = mapped_column(Boolean, nullable=False)


class MarketIndicator(Base):
    """Versioned indicator values associated with a candle."""

    __tablename__ = "market_indicators"
    __table_args__ = (
        UniqueConstraint(
            "symbol_id",
            "timeframe",
            "candle_time",
            "calculation_version",
        ),
    )

    id: Mapped[UUID] = uuid_column()
    symbol_id: Mapped[UUID] = mapped_column(ForeignKey("symbols.id"), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    candle_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    calculation_version: Mapped[str] = mapped_column(String(64), nullable=False)
    values: Mapped[dict[str, Any]] = mapped_column(StructuredJSON, nullable=False)


class MarketSession(Base):
    """Trading-session metadata for a symbol and time window."""

    __tablename__ = "market_sessions"

    id: Mapped[UUID] = uuid_column()
    symbol_id: Mapped[UUID] = mapped_column(ForeignKey("symbols.id"), nullable=False)
    session_name: Mapped[str] = mapped_column(String(32), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Strategy(Base, TimestampMixin):
    """Versioned deterministic strategy configuration."""

    __tablename__ = "strategies"

    id: Mapped[UUID] = uuid_column()
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    configuration: Mapped[dict[str, Any]] = mapped_column(
        StructuredJSON, nullable=False
    )
    active: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    __table_args__ = (UniqueConstraint("name", "version"),)


class Signal(Base):
    """Generated signal and its durable lifecycle state."""

    __tablename__ = "signals"
    __table_args__ = (
        UniqueConstraint("idempotency_key"),
        Index("ix_signals_symbol_generated", "symbol_id", "generated_at"),
        Index("ix_signals_status_generated", "status", "generated_at"),
    )

    id: Mapped[UUID] = uuid_column()
    symbol_id: Mapped[UUID] = mapped_column(ForeignKey("symbols.id"), nullable=False)
    strategy_id: Mapped[UUID] = mapped_column(
        ForeignKey("strategies.id"), nullable=False
    )
    timeframe: Mapped[str] = mapped_column(String(8), nullable=False)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    entry_min: Mapped[Decimal] = mapped_column(Financial, nullable=False)
    entry_max: Mapped[Decimal] = mapped_column(Financial, nullable=False)
    stop_loss: Mapped[Decimal] = mapped_column(Financial, nullable=False)
    take_profit: Mapped[Decimal] = mapped_column(Financial, nullable=False)
    take_profit_1: Mapped[Decimal | None] = mapped_column(Financial)
    take_profit_2: Mapped[Decimal | None] = mapped_column(Financial)
    take_profit_3: Mapped[Decimal | None] = mapped_column(Financial)
    trading_session: Mapped[str | None] = mapped_column(String(32))
    strategy_name: Mapped[str | None] = mapped_column(String(64))
    performance_metadata: Mapped[dict[str, Any]] = mapped_column(
        StructuredJSON, nullable=False, default=dict
    )
    risk_reward: Mapped[Decimal] = mapped_column(Financial, nullable=False)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class SignalAnalysis(Base):
    """A provider-specific analysis associated with a signal."""

    __tablename__ = "signal_analyses"
    __table_args__ = (Index("ix_signal_analyses_signal_id", "signal_id"),)

    id: Mapped[UUID] = uuid_column()
    signal_id: Mapped[UUID] = mapped_column(ForeignKey("signals.id"), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    response: Mapped[dict[str, Any]] = mapped_column(StructuredJSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class RiskAssessment(Base):
    """Deterministic risk decision for a signal."""

    __tablename__ = "risk_assessments"
    __table_args__ = (Index("ix_risk_assessments_signal_id", "signal_id"),)

    id: Mapped[UUID] = uuid_column()
    signal_id: Mapped[UUID] = mapped_column(
        ForeignKey("signals.id"), nullable=False, unique=True
    )
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    risk_per_trade: Mapped[Decimal] = mapped_column(Numeric(8, 6), nullable=False)
    position_size: Mapped[Decimal | None] = mapped_column(Financial)
    monetary_risk: Mapped[Decimal | None] = mapped_column(Financial)
    reasons: Mapped[list[str]] = mapped_column(StructuredJSON, nullable=False)
    assessed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class UserExecution(Base):
    """User-reported manual execution of a signal."""

    __tablename__ = "user_executions"

    id: Mapped[UUID] = uuid_column()
    signal_id: Mapped[UUID] = mapped_column(ForeignKey("signals.id"), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    volume: Mapped[Decimal | None] = mapped_column(Financial)
    entry_price: Mapped[Decimal | None] = mapped_column(Financial)
    broker_ticket: Mapped[str | None] = mapped_column(String(64), unique=True)
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    execution_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", StructuredJSON, nullable=False
    )


class TradeOutcome(Base):
    """Closed outcome reported for a manual execution."""

    __tablename__ = "trade_outcomes"

    id: Mapped[UUID] = uuid_column()
    execution_id: Mapped[UUID] = mapped_column(
        ForeignKey("user_executions.id"), nullable=False, unique=True
    )
    actor_id: Mapped[str] = mapped_column(String(128), nullable=False)
    label: Mapped[str] = mapped_column(String(16), nullable=False)
    exit_price: Mapped[Decimal] = mapped_column(Financial, nullable=False)
    pnl: Mapped[Decimal] = mapped_column(Financial, nullable=False)
    r_multiple: Mapped[Decimal] = mapped_column(Financial, nullable=False)
    closed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)


class TradeExit(Base):
    """Immutable partial-exit event for an actual or simulated trade."""

    __tablename__ = "trade_exits"
    __table_args__ = (
        UniqueConstraint(
            "performance_trade_id", "target", name="uq_trade_exits_target"
        ),
        Index("ix_trade_exits_trade_id", "performance_trade_id"),
    )

    id: Mapped[UUID] = uuid_column()
    performance_trade_id: Mapped[UUID] = mapped_column(
        ForeignKey("performance_trades.id"), nullable=False
    )
    target: Mapped[str] = mapped_column(String(8), nullable=False)
    price: Mapped[Decimal] = mapped_column(Financial, nullable=False)
    allocation: Mapped[Decimal] = mapped_column(Numeric(8, 6), nullable=False)
    realized_r: Mapped[Decimal] = mapped_column(Financial, nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    source: Mapped[str] = mapped_column(String(16), nullable=False)


class PerformanceTrade(Base):
    """Auditable performance record, explicitly actual or simulated."""

    __tablename__ = "performance_trades"
    __table_args__ = (
        UniqueConstraint(
            "signal_id", "source", name="uq_performance_trade_signal_source"
        ),
        Index("ix_performance_trades_closed_at", "closed_at"),
        Index("ix_performance_trades_signal_id", "signal_id"),
        Index("ix_performance_trades_outcome_status", "outcome", "status"),
    )

    id: Mapped[UUID] = uuid_column()
    signal_id: Mapped[UUID] = mapped_column(ForeignKey("signals.id"), nullable=False)
    execution_id: Mapped[UUID | None] = mapped_column(ForeignKey("user_executions.id"))
    broker_ticket: Mapped[str | None] = mapped_column(String(64), unique=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    entry_price: Mapped[Decimal | None] = mapped_column(Financial)
    realized_pnl: Mapped[Decimal | None] = mapped_column(Financial)
    realized_r: Mapped[Decimal | None] = mapped_column(Financial)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    performance_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", StructuredJSON, nullable=False, default=dict
    )


class AiModelRun(Base):
    """Auditable provider request and response metadata."""

    __tablename__ = "ai_model_runs"

    id: Mapped[UUID] = uuid_column()
    signal_id: Mapped[UUID | None] = mapped_column(ForeignKey("signals.id"))
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    response_hash: Mapped[str | None] = mapped_column(String(128))
    input_metadata: Mapped[dict[str, Any]] = mapped_column(
        StructuredJSON, nullable=False
    )
    output_metadata: Mapped[dict[str, Any] | None] = mapped_column(StructuredJSON)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LearningDataset(Base):
    """Versioned dataset used for supervised learning."""

    __tablename__ = "learning_datasets"

    id: Mapped[UUID] = uuid_column()
    dataset_version: Mapped[str] = mapped_column(String(64), unique=True)
    source_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    artifact_uri: Mapped[str | None] = mapped_column(String(512))
    dataset_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", StructuredJSON, nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class BacktestRun(Base):
    """Reproducible historical strategy evaluation."""

    __tablename__ = "backtest_runs"

    id: Mapped[UUID] = uuid_column()
    strategy_id: Mapped[UUID] = mapped_column(
        ForeignKey("strategies.id"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    configuration: Mapped[dict[str, Any]] = mapped_column(
        StructuredJSON, nullable=False
    )
    results: Mapped[dict[str, Any] | None] = mapped_column(StructuredJSON)


class SystemEvent(Base):
    """Operational and audit event."""

    __tablename__ = "system_events"

    id: Mapped[UUID] = uuid_column()
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    event_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", StructuredJSON, nullable=False
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class EconomicEvent(Base):
    """Monitored macroeconomic calendar event."""

    __tablename__ = "economic_events"
    __table_args__ = (
        UniqueConstraint("event_key", name="uq_economic_events_key"),
        Index("ix_economic_events_scheduled", "scheduled_at"),
        Index("ix_economic_events_impact", "impact_level"),
        Index("ix_economic_events_currency", "currency"),
    )

    id: Mapped[UUID] = uuid_column()
    event_key: Mapped[str] = mapped_column(String(128), nullable=False)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    country: Mapped[str] = mapped_column(String(8), default="USD", nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="USD", nullable=False)
    scheduled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    impact_level: Mapped[str] = mapped_column(
        String(16), nullable=False
    )  # "HIGH", "MEDIUM", "LOW"
    previous_value: Mapped[Decimal | None] = mapped_column(Financial)
    previous_raw: Mapped[str | None] = mapped_column(String(64))
    forecast_value: Mapped[Decimal | None] = mapped_column(Financial)
    forecast_raw: Mapped[str | None] = mapped_column(String(64))
    actual_value: Mapped[Decimal | None] = mapped_column(Financial)
    actual_raw: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(
        String(32), default="SCHEDULED", nullable=False
    )  # "SCHEDULED", "RELEASED", "CANCELLED", "REVISED"
    source: Mapped[str] = mapped_column(
        String(64), default="FOREX_FACTORY", nullable=False
    )
    raw_payload: Mapped[dict[str, Any] | None] = mapped_column(StructuredJSON)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class NewsImpactAnalysis(Base):
    """Fundamental analysis of an economic event's impact on Gold."""

    __tablename__ = "news_impact_analysis"
    __table_args__ = (
        Index("ix_news_impact_event_id", "event_id"),
        Index("ix_news_impact_analyzed_at", "analyzed_at"),
    )

    id: Mapped[UUID] = uuid_column()
    event_id: Mapped[UUID] = mapped_column(
        ForeignKey("economic_events.id"), nullable=False
    )
    analyzed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    surprise_magnitude: Mapped[Decimal | None] = mapped_column(Financial)
    fed_policy_impact: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # "HAWKISH", "DOVISH", "NEUTRAL", "UNCERTAIN"
    gold_bias: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # "BULLISH GOLD", "BEARISH GOLD", "NEUTRAL GOLD", "HIGH UNCERTAINTY"
    fundamental_score: Mapped[int] = mapped_column(
        Integer, nullable=False
    )  # -100 to +100
    confidence_score: Mapped[int] = mapped_column(Integer, nullable=False)  # 0 to 100
    narrative: Mapped[str] = mapped_column(Text, nullable=False)
    analysis_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", StructuredJSON, nullable=False, default=dict
    )


class GoldFundamentalSentiment(Base):
    """Aggregate macroeconomic sentiment snapshot for XAU/USD."""

    __tablename__ = "gold_fundamental_sentiment"
    __table_args__ = (Index("ix_gold_fundamental_calculated_at", "calculated_at"),)

    id: Mapped[UUID] = uuid_column()
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    current_bias: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # "BULLISH GOLD", "BEARISH GOLD", "NEUTRAL GOLD", "HIGH UNCERTAINTY"
    net_score: Mapped[int] = mapped_column(Integer, nullable=False)  # -100 to +100
    real_yield_factor: Mapped[Decimal | None] = mapped_column(Financial)
    dxy_momentum_factor: Mapped[Decimal | None] = mapped_column(Financial)
    regime: Mapped[str] = mapped_column(String(64), nullable=False)
    sentiment_metadata: Mapped[dict[str, Any]] = mapped_column(
        "metadata", StructuredJSON, nullable=False, default=dict
    )


class NewsTradingRestriction(Base):
    """Audit log of blackout windows and stabilization periods."""

    __tablename__ = "news_trading_restrictions"
    __table_args__ = (
        Index("ix_news_restrictions_status", "restriction_status"),
        Index("ix_news_restrictions_window", "blackout_start", "blackout_end"),
    )

    id: Mapped[UUID] = uuid_column()
    event_id: Mapped[UUID | None] = mapped_column(ForeignKey("economic_events.id"))
    blackout_start: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    blackout_end: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    actual_resumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    restriction_status: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # "PENDING", "ACTIVE", "STABILIZATION_HOLD", "CLEARED"
    extended_for_stability: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    exit_spread: Mapped[Decimal | None] = mapped_column(Financial)
    exit_atr_ratio: Mapped[Decimal | None] = mapped_column(Financial)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class NewsSignalCorrelation(Base):
    """Link between an issued signal and the fundamental & news context."""

    __tablename__ = "news_signal_correlation"
    __table_args__ = (
        UniqueConstraint("signal_id", name="uq_news_signal_correlation_signal"),
        Index("ix_news_signal_alignment", "alignment_status"),
    )

    id: Mapped[UUID] = uuid_column()
    signal_id: Mapped[UUID] = mapped_column(ForeignKey("signals.id"), nullable=False)
    impact_analysis_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("news_impact_analysis.id")
    )
    sentiment_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("gold_fundamental_sentiment.id")
    )
    technical_score: Mapped[int] = mapped_column(Integer, nullable=False)
    fundamental_score: Mapped[int] = mapped_column(Integer, nullable=False)
    news_risk_score: Mapped[int] = mapped_column(Integer, nullable=False)
    alignment_status: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # "ALIGNED", "DIVERGENT", "NEUTRAL_NEWS", "BLOCKED_BY_NEWS"
    decision_override: Mapped[str] = mapped_column(
        String(32), nullable=False
    )  # "PASSED", "PENALIZED", "BLOCKED"
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class NotificationPreference(Base):
    """Configurable Telegram notification preferences and schedule."""

    __tablename__ = "notification_preferences"

    id: Mapped[UUID] = uuid_column()
    singleton_key: Mapped[str] = mapped_column(
        String(32), default="default", unique=True, nullable=False
    )
    enable_new_signal: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    enable_trade_live: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    enable_trade_progress: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    enable_trade_completed: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    enable_daily_report: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    enable_weekly_report: Mapped[bool] = mapped_column(
        Boolean, default=True, nullable=False
    )
    daily_report_time: Mapped[str] = mapped_column(
        String(5), default="22:00", nullable=False
    )
    weekly_report_day: Mapped[str] = mapped_column(
        String(16), default="FRIDAY", nullable=False
    )
    weekly_report_time: Mapped[str] = mapped_column(
        String(5), default="22:05", nullable=False
    )
    timezone: Mapped[str] = mapped_column(
        String(64), default="Africa/Casablanca", nullable=False
    )
    language: Mapped[str] = mapped_column(String(8), default="en", nullable=False)
    logo_path: Mapped[str | None] = mapped_column(String(256))
    brand_name: Mapped[str] = mapped_column(
        String(128), default="XAUUSD Gold Signal Engine", nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )


class NotificationDelivery(Base):
    """Durable, idempotent audit log of every Telegram notification."""

    __tablename__ = "notification_deliveries"
    __table_args__ = (
        UniqueConstraint("event_key", name="uq_notification_deliveries_event_key"),
        Index("ix_notification_deliveries_status", "status"),
        Index("ix_notification_deliveries_event_type", "event_type"),
        Index("ix_notification_deliveries_created_at", "created_at"),
        Index("ix_notification_deliveries_signal_id", "signal_id"),
        Index(
            "ix_notification_deliveries_lookup",
            "signal_id",
            "event_type",
            "chat_id",
        ),
    )

    id: Mapped[UUID] = uuid_column()
    event_key: Mapped[str] = mapped_column(String(192), nullable=False)
    event_type: Mapped[str] = mapped_column(String(48), nullable=False)
    signal_id: Mapped[UUID | None] = mapped_column(ForeignKey("signals.id"))
    chat_id: Mapped[str] = mapped_column(String(64), nullable=False)
    telegram_message_id: Mapped[int | None] = mapped_column(BigInteger)
    reply_to_message_id: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text)
    payload_preview: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
