"""Telegram domain values."""

from dataclasses import dataclass
from datetime import datetime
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
    partial_tp_allocations: tuple[Decimal, Decimal, Decimal] = ()
    trade_management_notes: tuple[str, ...] = ()
