"""Market-data scheduler tests."""

from datetime import UTC, datetime

import pytest

from app.market_data.errors import MarketDataGapError
from app.market_data.scheduler import MarketDataScheduler


def test_scheduler_runs_m15_and_h1_at_hour_boundary() -> None:
    calls: list[str] = []
    scheduler = MarketDataScheduler(
        {"M15": lambda: calls.append("M15"), "H1": lambda: calls.append("H1")}
    )

    assert scheduler.run_due(datetime(2026, 1, 1, 12, 0, tzinfo=UTC)) == (
        "M15",
        "H1",
    )
    assert calls == ["M15", "H1"]


def test_scheduler_rejects_unsupported_job() -> None:
    with pytest.raises(ValueError, match="only M15"):
        MarketDataScheduler({"M5": lambda: None})


def test_gap_error_is_a_market_data_error() -> None:
    assert issubclass(MarketDataGapError, RuntimeError)


# --- DEFECT-08: Scheduler jitter fix tests ---


def test_scheduler_does_not_double_fire_on_same_boundary() -> None:
    """Calling run_due twice for the same candle boundary should fire only once."""
    calls: list[str] = []
    scheduler = MarketDataScheduler({"M15": lambda: calls.append("M15")})

    # First call at 12:15:00 — should fire
    t1 = datetime(2026, 1, 1, 12, 15, 0, tzinfo=UTC)
    assert scheduler.run_due(t1) == ("M15",)
    # Second call at 12:15:01 (same boundary) — should NOT fire
    t2 = datetime(2026, 1, 1, 12, 15, 1, tzinfo=UTC)
    assert scheduler.run_due(t2) == ()
    assert calls == ["M15"]


def test_scheduler_fires_even_when_second_is_past_two() -> None:
    """Old implementation required now.second < 2; the fix removes that limit.

    The scheduler should fire at second=5, second=30, etc. as long as the
    boundary hasn't been executed yet.
    """
    calls: list[str] = []
    scheduler = MarketDataScheduler({"M15": lambda: calls.append("M15")})

    # Call with second=5 — old code would miss this, new code fires
    t = datetime(2026, 1, 1, 12, 30, 5, tzinfo=UTC)
    assert scheduler.run_due(t) == ("M15",)
    assert calls == ["M15"]


def test_scheduler_fires_again_at_next_boundary() -> None:
    """After firing at one M15 boundary, the next boundary should fire."""
    calls: list[str] = []
    scheduler = MarketDataScheduler({"M15": lambda: calls.append("M15")})

    # Fire at 12:15
    scheduler.run_due(datetime(2026, 1, 1, 12, 15, 0, tzinfo=UTC))
    # Fire at 12:30 (next boundary)
    scheduler.run_due(datetime(2026, 1, 1, 12, 30, 0, tzinfo=UTC))
    assert calls == ["M15", "M15"]


def test_scheduler_h1_fires_only_at_hour_mark() -> None:
    """H1 should not fire again at :15 if 12:00 was already executed."""
    calls: list[str] = []
    scheduler = MarketDataScheduler({"H1": lambda: calls.append("H1")})

    # Execute at :00 first (boundary = 12:00)
    scheduler.run_due(datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC))
    assert calls == ["H1"]
    calls.clear()

    # :15 — same H1 boundary (12:00), should NOT fire again
    scheduler.run_due(datetime(2026, 1, 1, 12, 15, 0, tzinfo=UTC))
    assert calls == []

    # :30 — still same H1 boundary (12:00), should NOT fire again
    scheduler.run_due(datetime(2026, 1, 1, 12, 30, 0, tzinfo=UTC))
    assert calls == []

    # 13:00 — NEW H1 boundary, should fire
    scheduler.run_due(datetime(2026, 1, 1, 13, 0, 0, tzinfo=UTC))
    assert calls == ["H1"]


def test_scheduler_mid_candle_poll_does_not_fire() -> None:
    """A poll at second=30, minute=7 (not on any boundary) should not fire."""
    calls: list[str] = []
    scheduler = MarketDataScheduler({"M15": lambda: calls.append("M15")})

    # First, consume the 12:00 boundary
    scheduler.run_due(datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC))
    calls.clear()

    # 12:07:30 — still in the 12:00 boundary, already executed
    scheduler.run_due(datetime(2026, 1, 1, 12, 7, 30, tzinfo=UTC))
    assert calls == []
