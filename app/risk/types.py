"""Risk-engine input and output types."""

from dataclasses import dataclass
from decimal import Decimal

from app.market_data.types import SymbolSpecification


@dataclass(frozen=True, slots=True)
class RiskContext:
    """All values required for an independent risk assessment."""

    direction: str
    entry_price: Decimal
    stop_loss: Decimal | None
    take_profit: Decimal | None
    account_equity: Decimal
    risk_per_trade: Decimal
    max_risk_per_trade: Decimal
    min_risk_reward: Decimal
    simultaneous_trades: int
    max_simultaneous_trades: int
    daily_drawdown: Decimal
    max_daily_drawdown: Decimal
    spread: Decimal
    max_spread: Decimal
    symbol_specification: SymbolSpecification
    prices_are_stale: bool = False
    sl_required: bool = True
    tp_required: bool = True
    daily_risk_allocated: Decimal = Decimal("0")
    max_daily_risk_budget: Decimal = Decimal("0.02")
    consecutive_losses: int = 0
    max_consecutive_losses: int = 3
    cooldown_active: bool = False
    volatility_valid: bool = True
    news_blackout: bool = False
    commission_per_lot: Decimal = Decimal("0")
    slippage: Decimal = Decimal("0")
    include_spread_in_sizing: bool = False


@dataclass(frozen=True, slots=True)
class RiskAssessment:
    """Decision and auditable reasons returned by the Risk Engine."""

    accepted: bool
    reasons: tuple[str, ...]
    position_size: Decimal | None
    monetary_risk: Decimal | None
    risk_reward: Decimal | None
    status: str = "APPROVED"  # "APPROVED" or "REJECTED"
