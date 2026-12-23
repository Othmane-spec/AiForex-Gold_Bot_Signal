import pandas as pd
import pytest

from app.market_data.decision_quality import validate_ema200_history
from app.market_data.errors import DataValidationError
from app.market_data.qualified_history import (
    qualified_grid,
    qualified_pairs,
    validate_historical_coverage,
)
from ops.phase1_qualification import expected_quarters


@pytest.mark.parametrize("timeframe", ["H1", "M15"])
def test_calendar_matches_audit_model(timeframe: str) -> None:
    expected = expected_quarters()
    if timeframe == "H1":
        expected = expected.floor("h").unique()
    grid = qualified_grid(timeframe)
    assert grid.equals(expected)
    validate_historical_coverage(grid[-1250:], timeframe)
    with pytest.raises(DataValidationError, match="calendar mismatch"):
        validate_historical_coverage(grid[-1250:].delete(5), timeframe)


def test_exact_historical_weekend_only() -> None:
    pairs = qualified_pairs("H1")
    start = pd.Timestamp("2026-10-02T19:00:00Z")
    end = pd.Timestamp("2026-10-04T22:00:00Z")
    assert (start, end) in pairs
    assert (start - pd.Timedelta(hours=1), end) not in pairs
    assert (start, end + pd.Timedelta(hours=1)) not in pairs
    assert (
        pd.Timestamp("2027-01-01T19:00:00Z"),
        pd.Timestamp("2027-01-03T22:00:00Z"),
    ) not in pairs


def test_full_warmup_uses_bounded_calendar_and_rejects_missing_bar() -> None:
    def frames(timeframe: str) -> pd.DataFrame:
        index = qualified_grid(timeframe)[-1251:]
        return pd.DataFrame(
            {
                "open": 100.0,
                "high": 101.0,
                "low": 99.0,
                "close": 100.0,
                "tick_volume": 4 if timeframe == "H1" else 1,
                "is_complete": True,
            },
            index=index,
        )

    h1, m15 = frames("H1"), frames("M15").tail(1250)
    now = pd.Timestamp("2026-12-21T21:00:00Z").to_pydatetime()
    since = pd.Timestamp("2026-09-01T09:00:00Z").to_pydatetime()
    validate_ema200_history("XAUUSD", h1.tail(1250), m15, now, since)
    broken = h1.drop(h1.index[10])
    with pytest.raises(DataValidationError, match="calendar mismatch"):
        validate_ema200_history("XAUUSD", broken, m15, now, since)
