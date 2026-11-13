"""Strategy contracts and shared result types."""

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Protocol

from app.analysis.market_structure import MarketStructure
from app.sessions.types import SessionContext


@dataclass(frozen=True, slots=True)
class StrategyContext:
    """Validated inputs supplied to a strategy."""

    symbol: str
    timeframe: str
    bid: Decimal
    ask: Decimal
    spread: Decimal
    max_spread: Decimal
    atr: Decimal
    min_risk_reward: Decimal
    h1_structure: MarketStructure
    m15_structure: MarketStructure
    m15_close: Decimal
    m15_pullback: bool
    bullish_confirmation: bool
    bearish_confirmation: bool
    news_status: str
    duplicate_setup: bool = False
    market_analysis: Any | None = None
    session_context: SessionContext | None = None


@dataclass(frozen=True, slots=True)
class StrategyDecision:
    """Trade candidate or explicit no-trade decision."""

    decision: str
    symbol: str
    direction: str | None
    reason: str
    entry_min: Decimal | None = None
    entry_max: Decimal | None = None
    stop_loss: Decimal | None = None
    take_profit: Decimal | None = None
    risk_reward: Decimal | None = None
    strategy_name: str | None = None
    market_regime: str | None = None
    confidence_score: int = 0
    detailed_reasons: tuple[str, ...] = ()
    trading_session: str | None = None
    take_profit_1: Decimal | None = None
    take_profit_2: Decimal | None = None
    take_profit_3: Decimal | None = None
    rr_1: Decimal | None = None
    rr_2: Decimal | None = None
    rr_3: Decimal | None = None
    partial_tp_allocations: tuple[Decimal, Decimal, Decimal] = (
        Decimal("0.40"),
        Decimal("0.35"),
        Decimal("0.25"),
    )
    trade_management_notes: tuple[str, ...] = ()


class Strategy(Protocol):
    """Interface implemented by each pluggable strategy."""

    name: str
    version: str

    def evaluate(self, context: StrategyContext) -> StrategyDecision:
        """Evaluate a validated market context."""
