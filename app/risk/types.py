"""Risk-engine input and output types."""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal

from app.market_data.types import SymbolSpecification
from app.risk.plan import PlanRisk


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
    targets: tuple[Decimal | None, ...] = ()
    allocations: tuple[Decimal, ...] = ()
    breakeven_mode: str = "NONE"
    entry_min: Decimal | None = None
    entry_max: Decimal | None = None
    rr_basis: str = "NET_WEIGHTED"
    account_currency: str = "USD"
    currency_digits: int = 2
    margin_free: Decimal | None = None
    broker_estimate: (
        Callable[[str, Decimal, Decimal, Decimal], tuple[Decimal, Decimal]] | None
    ) = None
    require_broker_checks: bool = False
    portfolio_reasons: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RiskAssessment:
    """Decision and auditable reasons returned by the Risk Engine."""

    accepted: bool
    reasons: tuple[str, ...]
    position_size: Decimal | None
    monetary_risk: Decimal | None
    risk_reward: Decimal | None
    status: str = "APPROVED"  # "APPROVED" or "REJECTED"
    plan: PlanRisk | None = None
    rr_basis: str = "NET_WEIGHTED"
    broker_margin: Decimal | None = None
    broker_stop_loss_money: Decimal | None = None
    currency: str = "USD"
