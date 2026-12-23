"""Typed market-data values shared by adapters and validators."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class Candle:
    """OHLCV candle normalized to UTC."""

    symbol: str
    timeframe: str
    open_time: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    tick_volume: int
    spread: Decimal | None
    is_complete: bool


@dataclass(frozen=True, slots=True)
class Tick:
    """Bid/ask snapshot normalized to UTC."""

    symbol: str
    timestamp: datetime
    bid: Decimal
    ask: Decimal

    @property
    def spread(self) -> Decimal:
        """Return the ask-minus-bid spread."""
        return self.ask - self.bid


@dataclass(frozen=True, slots=True)
class SymbolSpecification:
    """Broker contract details required for risk calculations."""

    symbol: str
    point: Decimal
    tick_size: Decimal
    tick_value: Decimal
    contract_size: Decimal
    volume_min: Decimal
    volume_max: Decimal
    volume_step: Decimal
    currency_profit: str
    tick_value_loss: Decimal | None = None
    tick_value_profit: Decimal | None = None
    stops_level_points: int | None = None
    volume_limit: Decimal | None = None
    captured_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class AccountSnapshot:
    """Account values captured from the broker at a point in time."""

    currency: str
    balance: Decimal
    equity: Decimal
    margin_free: Decimal
    captured_at: datetime
    open_positions: int | None = None
    account_key: str | None = None
    pending_orders: int | None = None
    currency_digits: int = 2
