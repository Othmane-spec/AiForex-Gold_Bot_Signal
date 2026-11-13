"""Backtesting inputs and outputs."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True, slots=True)
class BacktestConfig:
    """Explicit transaction-cost and execution assumptions."""

    initial_equity: Decimal
    spread: Decimal
    commission_per_volume: Decimal
    slippage: Decimal
    contract_size: Decimal
    volume_min: Decimal = Decimal("0")
    volume_max: Decimal = Decimal("Infinity")
    volume_step: Decimal = Decimal("0")
    price_tick: Decimal = Decimal("0")


@dataclass(frozen=True, slots=True)
class BacktestSignal:
    """Signal generated at a completed candle timestamp."""

    generated_at: datetime
    direction: str
    entry: Decimal
    stop_loss: Decimal
    take_profit: Decimal
    volume: Decimal


@dataclass(frozen=True, slots=True)
class BacktestTrade:
    """Simulated trade outcome."""

    signal: BacktestSignal
    executed_entry: Decimal
    exit_price: Decimal
    pnl: Decimal
    r_multiple: Decimal
    outcome: str
    closed_at: datetime


@dataclass(frozen=True, slots=True)
class BacktestMetrics:
    """Summary metrics calculated from simulated trades."""

    win_rate: Decimal
    profit_factor: Decimal
    expectancy: Decimal
    maximum_drawdown: Decimal
    average_win: Decimal
    average_loss: Decimal
    total_trades: int


@dataclass(frozen=True, slots=True)
class BacktestReport:
    """Reproducible backtest output and input fingerprints."""

    config_fingerprint: str
    data_fingerprint: str
    trades: tuple[BacktestTrade, ...]
    metrics: BacktestMetrics

    def as_results(self) -> dict[str, object]:
        """Return JSON-compatible persisted report metadata and metrics."""
        return {
            "config_fingerprint": self.config_fingerprint,
            "data_fingerprint": self.data_fingerprint,
            "metrics": {
                "win_rate": str(self.metrics.win_rate),
                "profit_factor": str(self.metrics.profit_factor),
                "expectancy": str(self.metrics.expectancy),
                "maximum_drawdown": str(self.metrics.maximum_drawdown),
                "average_win": str(self.metrics.average_win),
                "average_loss": str(self.metrics.average_loss),
                "total_trades": self.metrics.total_trades,
            },
        }
