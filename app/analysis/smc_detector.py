"""Smart Money Concepts (SMC) deterministic detector without look-ahead bias."""

from dataclasses import dataclass

import pandas as pd

from app.analysis.market_structure import confirmed_swings


@dataclass(frozen=True, slots=True)
class EqualLevel:
    """Equal Highs (EQH) or Equal Lows (EQL) liquidity pool."""

    level_type: str  # "EQH" or "EQL"
    price: float
    tolerance: float
    candle_indices: tuple[int, int]
    confirmed: bool


@dataclass(frozen=True, slots=True)
class FairValueGap:
    """Detected 3-candle Fair Value Gap (FVG)."""

    fvg_type: str  # "BULLISH" or "BEARISH"
    top: float
    bottom: float
    midpoint: float
    candle_index: int
    is_mitigated: bool


@dataclass(frozen=True, slots=True)
class LiquiditySweepResult:
    """Confirmed liquidity sweep event."""

    # "BULLISH" (swept lows, reversing up) or "BEARISH" (swept highs, reversing down)
    sweep_type: str
    level_swept: float
    sweep_extreme: float
    candle_index: int
    confirmed_close: float


@dataclass(frozen=True, slots=True)
class MarketStructureShiftResult:
    """Market Structure Shift (MSS) reversal confirmation."""

    shift_type: str  # "BULLISH" or "BEARISH"
    broken_level: float
    confirmation_close: float
    candle_index: int


def detect_equal_highs_lows(
    data: pd.DataFrame,
    atr_value: float,
    tolerance_atr_multiple: float = 0.15,
) -> tuple[EqualLevel, ...]:
    """Detect Equal Highs (EQH) and Equal Lows (EQL) within ATR tolerance."""
    if len(data) < 10 or atr_value <= 0:
        return ()

    swings = confirmed_swings(data)
    high_idx = swings.index[swings["swing_high"]].tolist()
    low_idx = swings.index[swings["swing_low"]].tolist()

    tolerance = atr_value * tolerance_atr_multiple
    results: list[EqualLevel] = []

    # Check consecutive swing highs
    for i in range(len(high_idx) - 1):
        idx1, idx2 = high_idx[i], high_idx[i + 1]
        val1 = float(swings.loc[idx1, "confirmed_swing_high"])
        val2 = float(swings.loc[idx2, "confirmed_swing_high"])
        if abs(val1 - val2) <= tolerance:
            pos1 = data.index.get_loc(idx1)
            pos2 = data.index.get_loc(idx2)
            assert isinstance(pos1, int) and isinstance(pos2, int)
            results.append(
                EqualLevel(
                    level_type="EQH",
                    price=round((val1 + val2) / 2.0, 5),
                    tolerance=round(tolerance, 5),
                    candle_indices=(pos1, pos2),
                    confirmed=True,
                )
            )

    # Check consecutive swing lows
    for i in range(len(low_idx) - 1):
        idx1, idx2 = low_idx[i], low_idx[i + 1]
        val1 = float(swings.loc[idx1, "confirmed_swing_low"])
        val2 = float(swings.loc[idx2, "confirmed_swing_low"])
        if abs(val1 - val2) <= tolerance:
            pos1 = data.index.get_loc(idx1)
            pos2 = data.index.get_loc(idx2)
            assert isinstance(pos1, int) and isinstance(pos2, int)
            results.append(
                EqualLevel(
                    level_type="EQL",
                    price=round((val1 + val2) / 2.0, 5),
                    tolerance=round(tolerance, 5),
                    candle_indices=(pos1, pos2),
                    confirmed=True,
                )
            )

    return tuple(results)


def detect_liquidity_sweep(
    data: pd.DataFrame,
    levels: list[float] | None = None,
    atr_value: float = 0.0,
    lookback_bars: int = 5,
) -> LiquiditySweepResult | None:
    """Detect if any of the recent candles completed a confirmed liquidity sweep."""
    if len(data) < 10:
        return None

    # Derive swing levels if none provided
    if not levels:
        swings = confirmed_swings(data)
        high_points = (
            swings.loc[swings["swing_high"], "confirmed_swing_high"].dropna().tolist()
        )
        low_points = (
            swings.loc[swings["swing_low"], "confirmed_swing_low"].dropna().tolist()
        )
    else:
        high_points = levels
        low_points = levels

    # Inspect the most recent completed candles
    check_window = data.iloc[-lookback_bars:]
    for idx_pos, (_, candle) in enumerate(check_window.iterrows()):
        high = float(candle["high"])
        low = float(candle["low"])
        close = float(candle["close"])
        candle_idx = len(data) - lookback_bars + idx_pos

        # Check Bearish Sweep (sweeps high, closes back below)
        for h in high_points:
            if high > h and close < h:
                # Confirmed bearish sweep
                return LiquiditySweepResult(
                    sweep_type="BEARISH",
                    level_swept=round(float(h), 5),
                    sweep_extreme=round(high, 5),
                    candle_index=candle_idx,
                    confirmed_close=round(close, 5),
                )

        # Check Bullish Sweep (sweeps low, closes back above)
        for level in low_points:
            if low < level and close > level:
                # Confirmed bullish sweep
                return LiquiditySweepResult(
                    sweep_type="BULLISH",
                    level_swept=round(float(level), 5),
                    sweep_extreme=round(low, 5),
                    candle_index=candle_idx,
                    confirmed_close=round(close, 5),
                )

    return None


def detect_displacement(
    candle_open: float,
    candle_high: float,
    candle_low: float,
    candle_close: float,
    atr_value: float,
    min_body_ratio: float = 0.65,
    min_atr_ratio: float = 0.9,
) -> str | None:
    """Detect strong directional displacement ('BULLISH', 'BEARISH', or None)."""
    total_range = candle_high - candle_low
    if total_range <= 0 or (atr_value > 0 and total_range < atr_value * min_atr_ratio):
        return None

    body = abs(candle_close - candle_open)
    if body / total_range < min_body_ratio:
        return None

    if candle_close > candle_open:
        return "BULLISH"
    elif candle_close < candle_open:
        return "BEARISH"
    return None


def detect_fair_value_gaps(
    data: pd.DataFrame,
    lookback_bars: int = 30,
) -> tuple[FairValueGap, ...]:
    """Detect valid, unmitigated Fair Value Gaps (FVG) across recent candles."""
    if len(data) < 4:
        return ()

    start_idx = max(2, len(data) - lookback_bars)
    fvgs: list[FairValueGap] = []

    for i in range(start_idx, len(data)):
        c0 = data.iloc[i - 2]
        _c1 = data.iloc[
            i - 1
        ]  # middle candle (unused directly but part of FVG pattern)
        c2 = data.iloc[i]

        # Bullish FVG: Low of candle 2 > High of candle 0
        if float(c2["low"]) > float(c0["high"]):
            top = float(c2["low"])
            bottom = float(c0["high"])
            midpoint = (top + bottom) / 2.0
            # Mitigated if subsequent prices pierced through bottom
            subsequent_low = float(data["low"].iloc[i:].min())
            is_mitigated = subsequent_low < bottom
            fvgs.append(
                FairValueGap(
                    fvg_type="BULLISH",
                    top=round(top, 5),
                    bottom=round(bottom, 5),
                    midpoint=round(midpoint, 5),
                    candle_index=i - 1,
                    is_mitigated=is_mitigated,
                )
            )

        # Bearish FVG: High of candle 2 < Low of candle 0
        elif float(c2["high"]) < float(c0["low"]):
            top = float(c0["low"])
            bottom = float(c2["high"])
            midpoint = (top + bottom) / 2.0
            subsequent_high = float(data["high"].iloc[i:].max())
            is_mitigated = subsequent_high > top
            fvgs.append(
                FairValueGap(
                    fvg_type="BEARISH",
                    top=round(top, 5),
                    bottom=round(bottom, 5),
                    midpoint=round(midpoint, 5),
                    candle_index=i - 1,
                    is_mitigated=is_mitigated,
                )
            )

    return tuple(fvgs)


def detect_market_structure_shift(
    data: pd.DataFrame,
    sweep: LiquiditySweepResult,
    lookback_after_sweep: int = 10,
) -> MarketStructureShiftResult | None:
    """Confirm a Market Structure Shift (MSS) after a confirmed liquidity sweep."""
    if sweep.candle_index >= len(data) or lookback_after_sweep <= 0:
        return None

    swings = confirmed_swings(data)
    sweep_idx = sweep.candle_index
    subsequent = data.iloc[sweep_idx : sweep_idx + lookback_after_sweep + 1]

    if subsequent.empty:
        return None

    if sweep.sweep_type == "BULLISH":
        # Swept lows -> looking for bullish MSS:
        # break above the most recent lower high prior to or during sweep
        high_points = swings.iloc[: sweep_idx + 1]
        prior_highs = high_points.loc[high_points["swing_high"], "confirmed_swing_high"]
        if prior_highs.empty:
            return None
        target_high = float(prior_highs.iloc[-1])

        for pos, (_, row) in enumerate(subsequent.iterrows()):
            if float(row["close"]) > target_high:
                return MarketStructureShiftResult(
                    shift_type="BULLISH",
                    broken_level=round(target_high, 5),
                    confirmation_close=round(float(row["close"]), 5),
                    candle_index=sweep_idx + pos,
                )

    elif sweep.sweep_type == "BEARISH":
        # Swept highs -> looking for bearish MSS: break below the most recent higher low
        low_points = swings.iloc[: sweep_idx + 1]
        prior_lows = low_points.loc[low_points["swing_low"], "confirmed_swing_low"]
        if prior_lows.empty:
            return None
        target_low = float(prior_lows.iloc[-1])

        for pos, (_, row) in enumerate(subsequent.iterrows()):
            if float(row["close"]) < target_low:
                return MarketStructureShiftResult(
                    shift_type="BEARISH",
                    broken_level=round(target_low, 5),
                    confirmation_close=round(float(row["close"]), 5),
                    candle_index=sweep_idx + pos,
                )

    return None
