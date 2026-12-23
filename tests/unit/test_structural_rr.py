from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pandas as pd
import pytest

from app.risk.plan import plan_risk
from app.risk.take_profit_engine import AdvancedTakeProfitEngine

D = Decimal


@pytest.mark.parametrize("direction", ["BUY", "SELL"])
def test_structural_plan_uses_closed_confirmed_level(direction: str) -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    index = pd.date_range(start, periods=8, freq="h")
    high = [101, 102, 130, 102, 101, 101, 160, 101]
    low = [99, 98, 70, 98, 99, 99, 40, 99]
    h1 = pd.DataFrame({"high": high, "low": low, "is_complete": True}, index=index)
    m15 = pd.DataFrame(
        {"high": 101, "low": 99, "is_complete": True},
        index=pd.date_range(start, periods=32, freq="15min"),
    )
    engine = AdvancedTakeProfitEngine()
    entry = D("100")
    stop = D("90") if direction == "BUY" else D("110")
    kwargs = dict(
        direction=direction,
        entry=entry,
        stop_loss=stop,
        tick_size=D("0.01"),
        h1=h1,
        m15=m15,
        spread=D("0.15"),
    )
    assert (
        engine.calculate_structural(**kwargs, as_of=start + timedelta(hours=4)) is None
    )
    plan = engine.calculate_structural(**kwargs, as_of=start + timedelta(hours=6))
    assert plan is not None
    assert plan.take_profit_2 == (D("130") if direction == "BUY" else D("70.15"))
    assert plan.take_profit_3 is None
    assert plan.partial_tp_allocations == (D(".4"), D(".6"), D("0"))
    assert plan == engine.calculate_structural(
        **{**kwargs, "h1": h1.iloc[:6], "m15": m15.iloc[:24]},
        as_of=start + timedelta(hours=6),
    )
    risk = plan_risk(
        direction=direction,
        entry=entry,
        stop=stop,
        targets=(plan.take_profit_1, plan.take_profit_2, None),
        allocations=plan.partial_tp_allocations,
        slippage=D(".2"),
        commission_r=D(".007"),
        breakeven_mode="TP2",
    )
    assert risk.net_weighted_rr > D("2")
    # A completed M15 revisit invalidates the H1 objective.
    touched = m15.copy()
    touched.loc[touched.index[21], "high" if direction == "BUY" else "low"] = (
        130 if direction == "BUY" else 70
    )
    assert (
        engine.calculate_structural(
            **{**kwargs, "m15": touched}, as_of=start + timedelta(hours=6)
        )
        is None
    )


def test_nearest_level_blocks_more_distant_objective() -> None:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    h1 = pd.DataFrame(
        {
            "high": [101, 102, 140, 102, 101, 102, 105, 102, 101, 101],
            "low": 99,
            "is_complete": True,
        },
        index=pd.date_range(start, periods=10, freq="h"),
    )
    m15 = pd.DataFrame(
        {"high": 101, "low": 99, "is_complete": True},
        index=pd.date_range(start, periods=40, freq="15min"),
    )
    assert (
        AdvancedTakeProfitEngine().calculate_structural(
            direction="BUY",
            entry=D("100"),
            stop_loss=D("90"),
            tick_size=D(".01"),
            h1=h1,
            m15=m15,
            as_of=start + timedelta(hours=10),
        )
        is None
    )
