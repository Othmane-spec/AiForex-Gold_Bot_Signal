"""Backtesting and chronological-split tests."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pandas as pd
import pytest

from app.backtesting.engine import BacktestEngine
from app.backtesting.historical import candles_to_dataframe
from app.backtesting.types import BacktestConfig, BacktestSignal
from app.backtesting.walk_forward import chronological_split, walk_forward_splits
from app.market_data.types import Candle


def _candles() -> pd.DataFrame:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    index = [start + timedelta(hours=i) for i in range(4)]
    return pd.DataFrame(
        {
            "open": [100, 100, 100, 100],
            "high": [101, 105, 101, 101],
            "low": [99, 99, 99, 99],
            "close": [100, 104, 100, 100],
        },
        index=index,
    )


def _config() -> BacktestConfig:
    return BacktestConfig(
        initial_equity=Decimal("10000"),
        spread=Decimal("1"),
        commission_per_volume=Decimal("1"),
        slippage=Decimal("0.5"),
        contract_size=Decimal("1"),
    )


def test_backtest_uses_future_candle_and_transaction_costs() -> None:
    signal = BacktestSignal(
        _candles().index[0],
        "BUY",
        Decimal("100"),
        Decimal("98"),
        Decimal("104"),
        Decimal("1"),
    )

    trades, metrics = BacktestEngine(_config()).run(_candles(), [signal])

    assert trades[0].outcome == "WIN"
    assert trades[0].executed_entry == Decimal("101")
    assert trades[0].pnl == Decimal("2")
    assert metrics.total_trades == 1


def test_same_candle_sl_and_tp_chooses_stop_loss() -> None:
    candles = _candles()
    candles.loc[candles.index[1], "low"] = 97
    signal = BacktestSignal(
        candles.index[0],
        "BUY",
        Decimal("100"),
        Decimal("98"),
        Decimal("104"),
        Decimal("1"),
    )

    trades, metrics = BacktestEngine(_config()).run(candles, [signal])

    assert trades[0].outcome == "AMBIGUOUS"
    assert trades[0].exit_price == Decimal("98")
    assert metrics.ambiguous_trades == 1
    assert metrics.total_trades == 0


@pytest.mark.parametrize("expiry_hours", [None, 1])
def test_backtest_skips_unfilled_entries(expiry_hours: int | None) -> None:
    candles = _candles()
    generated_at = candles.index[0]
    if expiry_hours is not None:
        candles.loc[candles.index[2], "high"] = 108
    signal = BacktestSignal(
        generated_at,
        "BUY",
        Decimal("107"),
        Decimal("98"),
        Decimal("110"),
        Decimal("1"),
        expires_at=generated_at + timedelta(hours=expiry_hours)
        if expiry_hours is not None
        else None,
    )
    trades, metrics = BacktestEngine(_config()).run(candles, [signal])
    assert trades == []
    assert metrics.total_trades == 0


def test_splits_are_chronological() -> None:
    data = pd.DataFrame({"close": range(10)})

    train, test = chronological_split(data, 0.6)
    windows = list(walk_forward_splits(data, 4, 2))

    assert len(train) == 6
    assert len(test) == 4
    assert train.index[-1] < test.index[0]
    assert len(windows) == 3


def test_holdout_does_not_carry_pending_training_signals() -> None:
    candles = _candles()
    candles.loc[candles.index[2], "high"] = 108
    signal = BacktestSignal(
        candles.index[0],
        "BUY",
        Decimal("107"),
        Decimal("98"),
        Decimal("110"),
        Decimal("1"),
    )
    training, validation = BacktestEngine(_config()).run_holdout(
        candles, [signal], train_ratio=0.5
    )
    assert training.period_end < validation.period_start
    assert training.trades == validation.trades == ()
    assert training.as_results()["config"]["slippage"] == "0.5"


def test_backtest_enforces_broker_volume_constraints_and_report_fingerprint() -> None:
    config = _config()
    constrained = BacktestConfig(
        initial_equity=config.initial_equity,
        spread=config.spread,
        commission_per_volume=config.commission_per_volume,
        slippage=config.slippage,
        contract_size=config.contract_size,
        volume_min=Decimal("0.1"),
        volume_max=Decimal("1"),
        volume_step=Decimal("0.1"),
    )
    signal = BacktestSignal(
        _candles().index[0],
        "BUY",
        Decimal("100"),
        Decimal("98"),
        Decimal("104"),
        Decimal("0.15"),
    )

    with pytest.raises(ValueError, match="volume"):
        BacktestEngine(constrained).run(_candles(), [signal])

    report = BacktestEngine(_config()).run_report(_candles(), [])
    assert len(report.config_fingerprint) == 64
    assert len(report.data_fingerprint) == 64
    assert report.as_results()["metrics"]["total_trades"] == 0


def test_validated_candles_are_gap_free_and_timezone_aware() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    candles = [
        Candle(
            "XAUUSD",
            "H1",
            start + timedelta(hours=index),
            Decimal("100"),
            Decimal("101"),
            Decimal("99"),
            Decimal("100"),
            10,
            None,
            True,
        )
        for index in range(2)
    ]

    frame = candles_to_dataframe(candles)

    assert list(frame.columns) == ["open", "high", "low", "close", "tick_volume"]
    assert frame.index.tz is not None
