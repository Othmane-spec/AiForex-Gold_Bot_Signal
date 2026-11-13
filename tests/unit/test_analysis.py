"""Technical-analysis tests with deterministic fixtures."""

import numpy as np
import pandas as pd
import pytest

from app.analysis.indicators import IndicatorConfig, calculate_indicators, ema
from app.analysis.market_structure import confirmed_swings


def _ohlc(rows: int = 220) -> pd.DataFrame:
    index = pd.date_range("2026-01-01", periods=rows, freq="h", tz="UTC")
    close = pd.Series(np.arange(100.0, 100.0 + rows), index=index)
    return pd.DataFrame(
        {
            "open": close - 0.5,
            "high": close + 1.0,
            "low": close - 1.0,
            "close": close,
            "is_complete": True,
        },
        index=index,
    )


def test_ema_is_causal_and_matches_known_two_point_sequence() -> None:
    values = pd.Series([1.0, 2.0, 3.0, 4.0])

    result = ema(values, 3)

    assert result.iloc[2] == pytest.approx(2.25)
    assert result.iloc[3] == pytest.approx(3.125)


def test_all_required_indicators_are_present_and_deterministic() -> None:
    data = _ohlc()

    result = calculate_indicators(data)

    assert {
        "ema_50",
        "ema_200",
        "rsi_14",
        "macd",
        "macd_signal",
        "macd_histogram",
        "atr_14",
        "adx_14",
        "bb_middle",
        "bb_upper",
        "bb_lower",
    }.issubset(result.columns)
    assert result["ema_200"].iloc[-1] == pytest.approx(230.63551325940512)


def test_incomplete_candles_are_rejected() -> None:
    data = _ohlc()
    data.loc[data.index[-1], "is_complete"] = False

    with pytest.raises(ValueError, match="incomplete"):
        calculate_indicators(data)


def test_swing_confirmation_does_not_mark_last_unconfirmed_rows() -> None:
    data = _ohlc(10)

    result = confirmed_swings(data, left=2, right=2)

    assert not result["swing_high"].iloc[-1]
    assert not result["swing_low"].iloc[-1]


def test_indicator_configuration_is_versioned_and_causal() -> None:
    data = _ohlc(220)
    config = IndicatorConfig(version="test-2026.11")

    full = calculate_indicators(data, config)
    prefix = calculate_indicators(data.iloc[:210], config)

    assert full.attrs["indicator_config_version"] == "test-2026.11"
    for column in (
        "ema_50",
        "ema_200",
        "rsi_14",
        "macd",
        "macd_signal",
        "macd_histogram",
        "atr_14",
        "adx_14",
        "bb_middle",
        "bb_upper",
        "bb_lower",
    ):
        assert full[column].iloc[209] == pytest.approx(prefix[column].iloc[-1])


def test_indicator_input_requires_unique_utc_timestamps() -> None:
    data = _ohlc()
    data.index = data.index.tz_convert("Europe/Paris")

    with pytest.raises(ValueError, match="UTC"):
        calculate_indicators(data)

    duplicate = _ohlc()
    duplicate.index = duplicate.index.where(
        duplicate.index != duplicate.index[-1], duplicate.index[-2]
    )
    with pytest.raises(ValueError, match="duplicate"):
        calculate_indicators(duplicate)


def test_confirmed_swing_keeps_original_swing_price() -> None:
    index = pd.date_range("2026-01-01", periods=7, freq="h", tz="UTC")
    data = pd.DataFrame(
        {
            "high": [1, 3, 2, 4, 3, 5, 4],
            "low": [0, -1, 0, 1, 2, 3, 4],
        },
        index=index,
    )

    result = confirmed_swings(data, left=1, right=1)

    assert result.loc[index[2], "swing_high"]
    assert result.loc[index[2], "confirmed_swing_high"] == 3
