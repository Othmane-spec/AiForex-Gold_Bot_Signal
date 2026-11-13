"""Unit tests for Technical Analysis Engine and Regime Classifier."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
import pandas as pd
import pytest

from app.analysis.indicators import IndicatorConfig
from app.analysis.ta_engine import TechnicalAnalysisEngine


def generate_synthetic_candles(n: int = 250, trend: str = "bullish") -> pd.DataFrame:
    """Generate realistic trending waves with swing peaks and valleys."""
    start = datetime(2026, 1, 1, 0, 0, tzinfo=UTC)
    records = []
    base_price = 2000.0

    for i in range(n):
        cycle_pos = i % 10
        if trend == "bullish":
            # Higher highs and higher lows in 10-bar waves
            macro_trend = (i // 10) * 8.0
            if cycle_pos < 7:
                # Wave up
                wave = cycle_pos * 2.0
            else:
                # Pullback
                wave = 14.0 - (cycle_pos - 6) * 2.5
            price = base_price + macro_trend + wave
        elif trend == "bearish":
            # Lower highs and lower lows
            macro_trend = -(i // 10) * 8.0
            if cycle_pos < 7:
                # Wave down
                wave = -cycle_pos * 2.0
            else:
                # Pullback up
                wave = -14.0 + (cycle_pos - 6) * 2.5
            price = base_price + macro_trend + wave
        else:
            price = base_price + (cycle_pos - 5) * 1.5

        open_p = price - 0.5
        close = price + 0.5
        high = max(open_p, close) + 1.5
        low = min(open_p, close) - 1.5

        records.append(
            {
                "open": open_p,
                "high": high,
                "low": low,
                "close": close,
                "tick_volume": 150,
            }
        )

    index = [start + timedelta(minutes=15 * i) for i in range(n)]
    return pd.DataFrame(records, index=pd.DatetimeIndex(index))


def test_ta_engine_bullish_regime():
    engine = TechnicalAnalysisEngine()
    h1_df = generate_synthetic_candles(250, trend="bullish")
    m15_df = generate_synthetic_candles(250, trend="bullish")

    analysis = engine.analyze(
        symbol="XAUUSD",
        h1_candles=h1_df,
        m15_candles=m15_df,
        bid=Decimal("2120.00"),
        ask=Decimal("2120.30"),
    )

    assert analysis.symbol == "XAUUSD"
    assert analysis.current_spread == Decimal("0.30")
    assert analysis.h1_regime.regime in {"BULLISH_TREND", "NORMAL", "UNCERTAIN"}
    assert analysis.h1_structure.trend == "BULLISH"
    assert "ema_20" in analysis.m15_indicators.columns
    assert "ema_50" in analysis.m15_indicators.columns
    assert "ema_200" in analysis.m15_indicators.columns


def test_ta_engine_bearish_regime():
    engine = TechnicalAnalysisEngine()
    h1_df = generate_synthetic_candles(250, trend="bearish")
    m15_df = generate_synthetic_candles(250, trend="bearish")

    analysis = engine.analyze(
        symbol="XAUUSD",
        h1_candles=h1_df,
        m15_candles=m15_df,
        bid=Decimal("1880.00"),
        ask=Decimal("1880.30"),
    )

    assert analysis.h1_structure.trend == "BEARISH"
    assert analysis.h1_regime.trend_direction == "BEARISH"
