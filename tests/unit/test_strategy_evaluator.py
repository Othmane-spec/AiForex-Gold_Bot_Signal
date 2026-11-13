"""Unit tests for StrategyEvaluator and financial backtest metrics."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
import pandas as pd
import pytest

from app.backtesting.strategy_evaluator import StrategyEvaluator
from app.backtesting.types import BacktestConfig, BacktestSignal


def test_strategy_evaluator_metrics():
    config = BacktestConfig(
        initial_equity=Decimal("100000"),
        spread=Decimal("0.20"),
        slippage=Decimal("0.10"),
        commission_per_volume=Decimal("5.0"),
        contract_size=Decimal("100"),
        volume_min=Decimal("0.01"),
        volume_max=Decimal("10.0"),
        volume_step=Decimal("0.01"),
        price_tick=Decimal("0.01"),
    )
    evaluator = StrategyEvaluator(config)

    start = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    idx = [start + timedelta(minutes=15 * i) for i in range(20)]
    candles = pd.DataFrame(
        {
            "open": [2000.0 + i for i in range(20)],
            "high": [2005.0 + i for i in range(20)],
            "low": [1995.0 + i for i in range(20)],
            "close": [2002.0 + i for i in range(20)],
        },
        index=pd.DatetimeIndex(idx),
    )

    signals = [
        BacktestSignal(
            direction="BUY",
            entry=Decimal("2000.0"),
            stop_loss=Decimal("1995.0"),
            take_profit=Decimal("2010.0"),
            volume=Decimal("1.0"),
            generated_at=idx[1],
        )
    ]

    metrics, trades = evaluator.evaluate_strategy("TEST_STRATEGY", candles, signals)
    assert metrics.strategy_name == "TEST_STRATEGY"
    assert metrics.total_trades == 1
    assert len(trades) == 1
    assert metrics.profit_factor >= 0.0
