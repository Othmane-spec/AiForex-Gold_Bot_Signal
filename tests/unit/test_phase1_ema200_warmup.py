"""Phase 1: separate causal EMA200 history from structural decision windows."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from app.analysis.indicators import calculate_indicators, ema
from app.analysis.multi_timeframe import analyze_multi_timeframe
from app.analysis.ta_engine import TechnicalAnalysisEngine
from app.market_data.decision_quality import validate_ema200_history
from app.market_data.errors import DataValidationError

# Synthetic continuous frames intentionally precede the bounded broker calendar.
NOW = datetime(2026, 8, 30, 14, tzinfo=UTC)


def frames():
    hours = pd.date_range(end=NOW - timedelta(hours=1), periods=1250, freq="h")
    closes = 3000.0 + np.sin(np.arange(1250) / 30) + np.arange(1250) * 0.1
    h1 = pd.DataFrame(
        {
            "open": closes,
            "high": closes + 1,
            "low": closes - 1,
            "close": closes,
            "tick_volume": 4,
            "is_complete": True,
        },
        index=hours,
    )
    quarters = pd.date_range(
        end=NOW - timedelta(minutes=15), periods=1250, freq="15min"
    )
    m15 = h1.loc[quarters.floor("h")].copy()
    m15.index = quarters
    m15["tick_volume"] = 1
    return h1, m15


def test_ema200_warmup_preserves_window_and_other_indicators():
    whole, _ = frames()
    recent = whole.tail(250)
    old = calculate_indicators(recent)
    new = calculate_indicators(recent, ema200_history=whole.close)
    pd.testing.assert_frame_equal(
        old.drop(columns="ema_200"), new.drop(columns="ema_200")
    )
    pd.testing.assert_series_equal(
        new.ema_200, ema(whole.close, 200).tail(250), check_names=False
    )
    assert abs(new.ema_200.iloc[-1] - old.ema_200.iloc[-1]) > 0.01


def test_warmup_applies_to_both_analysis_paths_without_widening():
    h, m = frames()
    kwargs = {"h1_ema200_history": h.close, "m15_ema200_history": m.close}
    analysis = analyze_multi_timeframe(h.tail(250), m.tail(250), **kwargs)
    market = TechnicalAnalysisEngine().analyze(
        "XAUUSD", h.tail(250), m.tail(250), Decimal("3000"), Decimal("3001"), **kwargs
    )
    for actual, expected in (
        (analysis.h1_indicators, h),
        (analysis.m15_indicators, m),
        (market.h1_indicators, h),
        (market.m15_indicators, m),
    ):
        assert len(actual) == 250
        assert actual.ema_200.iloc[-1] == pytest.approx(
            ema(expected.close, 200).iloc[-1]
        )


def test_unknown_or_unqualified_history_is_rejected():
    h, m = frames()
    with pytest.raises(DataValidationError, match="qualification boundary"):
        validate_ema200_history("XAUUSD", h, m, NOW, None)
    with pytest.raises(DataValidationError, match="unqualified history"):
        validate_ema200_history("XAUUSD", h, m, NOW, h.index[1].to_pydatetime())
    with pytest.raises(DataValidationError, match="1250"):
        validate_ema200_history(
            "XAUUSD", h.tail(1249), m, NOW, h.index[0].to_pydatetime()
        )
    validate_ema200_history("XAUUSD", h, m, NOW, h.index[0].to_pydatetime())


def test_warmup_rejects_mismatched_and_future_history():
    h, _ = frames()
    bad = h.close.copy()
    bad.iloc[-1] += 1
    with pytest.raises(ValueError, match="causal decision window"):
        calculate_indicators(h.tail(250), ema200_history=bad)
    bad = h.close.copy()
    bad.index = bad.index + timedelta(hours=1)
    with pytest.raises(ValueError, match="causal decision window"):
        calculate_indicators(h.tail(250), ema200_history=bad)
