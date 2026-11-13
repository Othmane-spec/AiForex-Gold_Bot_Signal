"""Tests for pullback detection and confirmation logic."""

from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from app.analysis.indicators import IndicatorConfig, calculate_indicators
from app.analysis.market_structure import MarketStructure
from app.analysis.pullback import (
    detect_bearish_confirmation,
    detect_bullish_confirmation,
    detect_m15_pullback,
)


def _sample_indicators() -> pd.DataFrame:
    """Generate sample M15 indicator DataFrame with 220 rows."""
    index = pd.date_range("2026-01-01", periods=220, freq="15min", tz="UTC")
    close = pd.Series(np.linspace(2000.0, 2050.0, 220), index=index)
    df = pd.DataFrame(
        {
            "open": close - 0.5,
            "high": close + 1.0,
            "low": close - 1.0,
            "close": close,
            "is_complete": True,
        },
        index=index,
    )
    return calculate_indicators(df)


def test_detect_bullish_pullback_near_ema() -> None:
    df = _sample_indicators()
    # In an uptrend, price is near EMA50
    structure = MarketStructure(
        trend="BULLISH",
        swing_high=2050.0,
        swing_low=2040.0,
        bos="BULLISH",
        choch=None,
        support=2040.0,
        resistance=2050.0,
        liquidity_sweep=None,
    )
    # Put latest low near EMA50
    ema50 = df["ema_50"].iloc[-1]
    df.loc[df.index[-1], "close"] = ema50 + 0.2
    df.loc[df.index[-1], "low"] = ema50 - 0.1

    assert detect_m15_pullback(df, structure)


def test_detect_bullish_pullback_near_support() -> None:
    df = _sample_indicators()
    structure = MarketStructure(
        trend="BULLISH",
        swing_high=2050.0,
        swing_low=2030.0,
        bos="BULLISH",
        choch=None,
        support=2030.0,
        resistance=2050.0,
        liquidity_sweep=None,
    )
    # Price pulls back near support
    df.loc[df.index[-1], "close"] = 2030.5
    df.loc[df.index[-1], "low"] = 2029.5
    df.loc[df.index[-1], "atr_14"] = 2.0

    assert detect_m15_pullback(df, structure)


def test_detect_bearish_pullback_near_ema() -> None:
    df = _sample_indicators()
    structure = MarketStructure(
        trend="BEARISH",
        swing_high=2060.0,
        swing_low=2010.0,
        bos="BEARISH",
        choch=None,
        support=2010.0,
        resistance=2060.0,
        liquidity_sweep=None,
    )
    ema50 = df["ema_50"].iloc[-1]
    df.loc[df.index[-1], "close"] = ema50 - 0.2
    df.loc[df.index[-1], "high"] = ema50 + 0.1

    assert detect_m15_pullback(df, structure)


def test_neutral_trend_never_pullback() -> None:
    df = _sample_indicators()
    structure = MarketStructure(
        trend="NEUTRAL",
        swing_high=None,
        swing_low=None,
        bos=None,
        choch=None,
        support=None,
        resistance=None,
        liquidity_sweep=None,
    )
    assert not detect_m15_pullback(df, structure)


def test_nan_indicators_return_false() -> None:
    df = _sample_indicators()
    structure = MarketStructure(
        trend="BULLISH",
        swing_high=2050.0,
        swing_low=2040.0,
        bos=None,
        choch=None,
        support=2040.0,
        resistance=2050.0,
        liquidity_sweep=None,
    )
    df.loc[df.index[-1], "ema_50"] = np.nan
    assert not detect_m15_pullback(df, structure)
    assert not detect_bullish_confirmation(df)
    assert not detect_bearish_confirmation(df)


def test_bullish_confirmation_success() -> None:
    df = _sample_indicators()
    ema50 = df["ema_50"].iloc[-1]
    df.loc[df.index[-1], "close"] = ema50 + 1.0
    df.loc[df.index[-1], "rsi_14"] = 55.0
    df.loc[df.index[-2], "macd_histogram"] = 0.10
    df.loc[df.index[-1], "macd_histogram"] = 0.25

    assert detect_bullish_confirmation(df)


def test_bullish_confirmation_rejected_when_rsi_too_low() -> None:
    df = _sample_indicators()
    ema50 = df["ema_50"].iloc[-1]
    df.loc[df.index[-1], "close"] = ema50 + 1.0
    df.loc[df.index[-1], "rsi_14"] = 35.0  # below 40
    df.loc[df.index[-2], "macd_histogram"] = 0.10
    df.loc[df.index[-1], "macd_histogram"] = 0.25

    assert not detect_bullish_confirmation(df)


def test_bearish_confirmation_success() -> None:
    df = _sample_indicators()
    ema50 = df["ema_50"].iloc[-1]
    df.loc[df.index[-1], "close"] = ema50 - 1.0
    df.loc[df.index[-1], "rsi_14"] = 45.0
    df.loc[df.index[-2], "macd_histogram"] = -0.10
    df.loc[df.index[-1], "macd_histogram"] = -0.25

    assert detect_bearish_confirmation(df)


def test_bearish_confirmation_rejected_when_rsi_too_high() -> None:
    df = _sample_indicators()
    ema50 = df["ema_50"].iloc[-1]
    df.loc[df.index[-1], "close"] = ema50 - 1.0
    df.loc[df.index[-1], "rsi_14"] = 65.0  # above 60
    df.loc[df.index[-2], "macd_histogram"] = -0.10
    df.loc[df.index[-1], "macd_histogram"] = -0.25

    assert not detect_bearish_confirmation(df)
