"""Causal market-structure features based on confirmed swing points."""

from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True, slots=True)
class MarketStructure:
    """Latest confirmed market-structure state."""

    trend: str
    swing_high: float | None
    swing_low: float | None
    bos: str | None
    choch: str | None
    support: float | None
    resistance: float | None
    liquidity_sweep: str | None


def confirmed_swings(data: pd.DataFrame, left: int = 2, right: int = 2) -> pd.DataFrame:
    """Mark swing highs/lows only after the required right-side confirmation."""
    if left <= 0 or right <= 0:
        raise ValueError("left and right windows must be positive")
    if not {"high", "low"}.issubset(data.columns):
        raise ValueError("high and low columns are required")
    if not data.index.is_monotonic_increasing:
        raise ValueError("input rows must be sorted in ascending time order")
    result = data.copy()

    left_high_max = result["high"].shift(1).rolling(left, min_periods=left).max()
    right_high_max = (
        result["high"]
        .iloc[::-1]
        .shift(1)
        .rolling(right, min_periods=right)
        .max()
        .iloc[::-1]
    )
    is_swing_high = (result["high"] >= left_high_max) & (
        result["high"] > right_high_max
    )

    left_low_min = result["low"].shift(1).rolling(left, min_periods=left).min()
    right_low_min = (
        result["low"]
        .iloc[::-1]
        .shift(1)
        .rolling(right, min_periods=right)
        .min()
        .iloc[::-1]
    )
    is_swing_low = (result["low"] <= left_low_min) & (result["low"] < right_low_min)

    high_candidates = result["high"].where(is_swing_high)
    low_candidates = result["low"].where(is_swing_low)

    result["swing_high"] = is_swing_high.shift(right, fill_value=False).astype(bool)
    result["swing_low"] = is_swing_low.shift(right, fill_value=False).astype(bool)
    result["confirmed_swing_high"] = high_candidates.shift(right)
    result["confirmed_swing_low"] = low_candidates.shift(right)
    return result


def analyze_structure(data: pd.DataFrame) -> MarketStructure:
    """Summarize trend, breaks, levels, and the latest liquidity sweep."""
    swings = confirmed_swings(data)
    high_points = swings.loc[swings["swing_high"], "confirmed_swing_high"]
    low_points = swings.loc[swings["swing_low"], "confirmed_swing_low"]
    if len(high_points) < 2 or len(low_points) < 2:
        return MarketStructure("NEUTRAL", None, None, None, None, None, None, None)

    latest_high, previous_high = high_points.iloc[-1], high_points.iloc[-2]
    latest_low, previous_low = low_points.iloc[-1], low_points.iloc[-2]
    bullish = latest_high > previous_high and latest_low > previous_low
    bearish = latest_high < previous_high and latest_low < previous_low
    trend = "BULLISH" if bullish else "BEARISH" if bearish else "NEUTRAL"
    close = data["close"].iloc[-1]
    bos = (
        "BULLISH" if close > latest_high else "BEARISH" if close < latest_low else None
    )
    choch = (
        "BEARISH"
        if trend == "BULLISH" and close < latest_low
        else "BULLISH"
        if trend == "BEARISH" and close > latest_high
        else None
    )
    sweep = (
        "BEARISH"
        if data["high"].iloc[-1] > latest_high and close < latest_high
        else "BULLISH"
        if data["low"].iloc[-1] < latest_low and close > latest_low
        else None
    )
    return MarketStructure(
        trend=trend,
        swing_high=float(latest_high),
        swing_low=float(latest_low),
        bos=bos,
        choch=choch,
        support=float(latest_low),
        resistance=float(latest_high),
        liquidity_sweep=sweep,
    )
