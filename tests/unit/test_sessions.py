"""Trading-session and take-profit tests."""

from datetime import UTC, datetime
from decimal import Decimal

import pandas as pd

from app.risk.take_profit_engine import AdvancedTakeProfitEngine
from app.sessions.session_engine import TradingSessionEngine
from app.sessions.types import SessionKind


def test_session_engine_applies_london_dst() -> None:
    engine = TradingSessionEngine()

    winter = engine.windows_for_date(datetime(2026, 1, 15, tzinfo=UTC))
    summer = engine.windows_for_date(datetime(2026, 7, 15, tzinfo=UTC))

    winter_london = next(item for item in winter if item.kind == SessionKind.LONDON)
    summer_london = next(item for item in summer if item.kind == SessionKind.LONDON)
    assert winter_london.starts_at.hour == 8
    assert summer_london.starts_at.hour == 7


def test_session_engine_calculates_asian_range_and_sweep() -> None:
    times = pd.to_datetime(
        [
            "2026-01-15 00:00",
            "2026-01-15 00:15",
            "2026-01-15 06:45",
            "2026-01-15 13:15",
        ],
        utc=True,
    )
    candles = pd.DataFrame(
        {
            "open": [100, 101, 102, 103],
            "high": [101, 102, 103, 105],
            "low": [99, 100, 101, 102],
            "close": [100, 101, 102, 103],
        },
        index=times,
    )
    context = TradingSessionEngine().build_context(
        candles, datetime(2026, 1, 15, 9, tzinfo=UTC)
    )

    asian = context.metrics_for(SessionKind.ASIAN)
    assert asian is not None
    assert asian.high is not None
    assert asian.low is not None
    assert asian.range_points == Decimal("4")
    assert any(event.direction == "BEARISH" for event in context.sweeps)


def test_take_profit_engine_uses_safe_targets_and_allocations() -> None:
    plan = AdvancedTakeProfitEngine().calculate(
        direction="BUY",
        entry=Decimal("100"),
        stop_loss=Decimal("90"),
        atr=Decimal("5"),
        tp3_structure=Decimal("135"),
    )

    assert plan.take_profit_1 == Decimal("110")
    assert plan.take_profit_2 == Decimal("120")
    assert plan.take_profit_3 == Decimal("135")
    assert plan.partial_tp_allocations == (
        Decimal("0.40"),
        Decimal("0.35"),
        Decimal("0.25"),
    )
