"""Unit tests for Smart Money Concepts (SMC) deterministic detector."""

from datetime import UTC, datetime, timedelta
import pandas as pd
import pytest

from app.analysis.smc_detector import (
    detect_displacement,
    detect_equal_highs_lows,
    detect_fair_value_gaps,
    detect_liquidity_sweep,
    detect_market_structure_shift,
)


def make_sample_ohlc(rows: list[tuple[float, float, float, float]]) -> pd.DataFrame:
    """Helper to generate candle DataFrame with UTC timestamps."""
    start = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    records = []
    for i, (o, h, l, c) in enumerate(rows):
        records.append(
            {
                "open": o,
                "high": h,
                "low": l,
                "close": c,
                "tick_volume": 100,
            }
        )
    index = [start + timedelta(minutes=15 * i) for i in range(len(rows))]
    return pd.DataFrame(records, index=pd.DatetimeIndex(index))


def test_detect_displacement():
    # Strong bullish displacement: body is 80% of range and range > ATR
    disp_bull = detect_displacement(
        candle_open=2000.0,
        candle_high=2020.0,
        candle_low=1999.0,
        candle_close=2018.0,
        atr_value=10.0,
    )
    assert disp_bull == "BULLISH"

    # Strong bearish displacement
    disp_bear = detect_displacement(
        candle_open=2018.0,
        candle_high=2020.0,
        candle_low=1995.0,
        candle_close=1997.0,
        atr_value=10.0,
    )
    assert disp_bear == "BEARISH"

    # Small doji candle: no displacement
    disp_none = detect_displacement(
        candle_open=2000.0,
        candle_high=2005.0,
        candle_low=1995.0,
        candle_close=2000.5,
        atr_value=10.0,
    )
    assert disp_none is None


def test_detect_fair_value_gaps():
    # 3-candle bullish FVG: c0 high=2000, c1 big green, c2 low=2005
    # Gap between 2000 and 2005
    candles = [
        (1990.0, 2000.0, 1985.0, 1995.0),  # 0
        (1995.0, 2015.0, 1994.0, 2012.0),  # 1 (displacement)
        (2012.0, 2020.0, 2005.0, 2018.0),  # 2 (low is 2005 > c0 high 2000)
        (2018.0, 2022.0, 2015.0, 2020.0),  # 3
    ]
    df = make_sample_ohlc(candles)
    fvgs = detect_fair_value_gaps(df)
    assert len(fvgs) >= 1
    bull_fvg = [f for f in fvgs if f.fvg_type == "BULLISH"][0]
    assert bull_fvg.bottom == 2000.0
    assert bull_fvg.top == 2005.0
    assert bull_fvg.midpoint == 2002.5


def test_detect_liquidity_sweep_and_mss():
    # Scenario:
    # Build clean confirmed swing high and low using left=2, right=2:
    # 0, 1: baseline
    # 2: swing high at 2015.0
    # 3, 4: confirmation of swing high
    # 5: swing low at 2000.0
    # 6, 7: confirmation of swing low
    # 8: sweep below 2000.0 (low 1995.0, close 2002.0)
    # 9: strong displacement closing at 2018.0 > 2015.0 (MSS confirmed)
    candles = [
        (2000.0, 2005.0, 1998.0, 2002.0),  # 0
        (2002.0, 2008.0, 2001.0, 2006.0),  # 1
        (2006.0, 2015.0, 2005.0, 2012.0),  # 2: Peak Swing High = 2015.0
        (2012.0, 2010.0, 2004.0, 2008.0),  # 3: right confirmation 1
        (2008.0, 2009.0, 2003.0, 2005.0),  # 4: right confirmation 2 -> 2015 confirmed
        (2005.0, 2006.0, 2000.0, 2002.0),  # 5: Swing Low = 2000.0
        (2002.0, 2005.0, 2001.0, 2004.0),  # 6: right confirmation 1
        (2004.0, 2006.0, 2002.0, 2004.0),  # 7: right confirmation 2 -> 2000 confirmed
        (2004.0, 2005.0, 1995.0, 2002.0),  # 8: Sweep low 1995 < 2000, close 2002 > 2000
        (2002.0, 2020.0, 2001.0, 2018.0),  # 9: Break of 2015.0 (close 2018) -> MSS
        (2018.0, 2022.0, 2015.0, 2020.0),  # 10
    ]
    df = make_sample_ohlc(candles)
    sweep = detect_liquidity_sweep(df, levels=[2000.0], atr_value=5.0, lookback_bars=5)
    assert sweep is not None
    assert sweep.sweep_type == "BULLISH"
    assert sweep.level_swept == 2000.0
    assert sweep.sweep_extreme == 1995.0

    mss = detect_market_structure_shift(df, sweep=sweep)
    assert mss is not None
    assert mss.shift_type == "BULLISH"
    assert mss.broken_level == 2015.0
    assert mss.confirmation_close == 2018.0
