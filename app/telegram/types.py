"""Telegram domain values and notification event payloads."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID


@dataclass(frozen=True, slots=True)
class SignalNotification:
    """Validated signal payload sent to an authorized Telegram user."""

    signal_id: UUID
    symbol: str
    direction: str
    timeframe: str
    entry_min: Decimal
    entry_max: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    risk_reward: Decimal
    market_context: str
    ai_consensus: str
    risk_validation: str
    generated_at: datetime
    expires_at: datetime
    strategy_name: str | None = None
    market_regime: str | None = None
    confidence_score: int | None = None
    reasons: tuple[str, ...] = ()
    trading_session: str | None = None
    take_profit_1: Decimal | None = None
    take_profit_2: Decimal | None = None
    take_profit_3: Decimal | None = None
    rr_1: Decimal | None = None
    rr_2: Decimal | None = None
    rr_3: Decimal | None = None
    partial_tp_allocations: tuple[Decimal, ...] = ()
    trade_management_notes: tuple[str, ...] = ()
    validation_mode: str | None = None
    simulation_plan_version: str | None = None
    gross_weighted_r: Decimal | None = None
    net_weighted_rr: Decimal | None = None
    rr_basis: str | None = None


@dataclass(frozen=True, slots=True)
class TradeLiveEvent:
    """Notification payload when a trade enters active execution."""

    signal_id: UUID
    symbol: str
    direction: str
    entry_price: Decimal
    current_price: Decimal
    floating_pips: Decimal
    activated_at: datetime
    duration_text: str = "0 minutes"


@dataclass(frozen=True, slots=True)
class TradeProgressEvent:
    """Notification payload for milestone events (TP1/TP2/TP3/BE/SL/Partial)."""

    signal_id: UUID
    symbol: str
    direction: str
    # TP1_REACHED, TP2_REACHED, TP3_REACHED, BREAK_EVEN,
    # SL_MODIFIED, PARTIAL_CLOSE, SL_REACHED
    event_label: str
    trigger_price: Decimal
    realized_pips: Decimal
    remaining_targets: tuple[str, ...]
    position_status: str
    occurred_at: datetime
    notes: str | None = None


@dataclass(frozen=True, slots=True)
class TradeCompletedEvent:
    """Notification payload when a trade is completely closed."""

    signal_id: UUID
    symbol: str
    direction: str
    entry_price: Decimal
    exit_price: Decimal
    result_label: (
        str  # TAKE PROFIT 1 / 2 / 3, STOP LOSS, BREAK-EVEN, MANUAL CLOSE, PARTIAL CLOSE
    )
    net_pips: Decimal
    gross_pips: Decimal
    financial_pnl: Decimal
    duration_text: str
    outcome: str  # WIN, LOSS, BREAK_EVEN, PARTIAL_WIN
    closed_at: datetime


@dataclass(frozen=True, slots=True)
class DailyReportData:
    """Aggregated daily XAUUSD trading and AI performance metrics."""

    report_date: date
    timezone_name: str
    winning_trades: int
    losing_trades: int
    break_even_trades: int
    total_trades: int
    total_profit_pips: Decimal
    total_loss_pips: Decimal
    net_pips: Decimal
    win_rate: Decimal
    average_rr: Decimal
    financial_pnl: Decimal
    best_trade_pips: Decimal
    worst_trade_pips: Decimal
    signals_generated: int
    signals_approved: int
    signals_rejected: int


@dataclass(frozen=True, slots=True)
class WeeklyReportData:
    """Aggregated weekly XAUUSD trading and AI performance metrics."""

    start_date: date
    end_date: date
    timezone_name: str
    total_trades: int
    winning_trades: int
    losing_trades: int
    break_even_trades: int
    win_rate: Decimal
    gross_profit_pips: Decimal
    gross_loss_pips: Decimal
    net_pips: Decimal
    financial_pnl: Decimal
    avg_profit_pips: Decimal
    avg_loss_pips: Decimal
    best_trade_pips: Decimal
    worst_trade_pips: Decimal
    average_rr: Decimal
    max_drawdown_pct: Decimal
    signals_generated: int
    signals_approved: int
    signals_rejected: int
    approval_rate: Decimal
