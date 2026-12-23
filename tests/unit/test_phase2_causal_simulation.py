"""Deterministic gate scenarios for causal-v2 and its transaction boundary."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.api.dashboard import _dashboard_cache, get_performance, list_performance_trades
from app.database.models.base import Base
from app.database.models.entities import (
    MarketCandle,
    PerformanceTrade,
    Signal,
    Strategy,
    Symbol,
    TradeExit,
)
from app.performance.outcome_engine import (
    VERSION,
    OutcomeCandle,
    OutcomeSignal,
    SimulationCosts,
    evaluate_simulated_signal,
)
from app.performance.simulation import evaluate_expired_signals
from app.risk.take_profit_engine import AdvancedTakeProfitEngine

T = datetime(2026, 1, 5, 12, tzinfo=UTC)
STEP = timedelta(minutes=15)
ALLOC = (D(".4"), D(".6"), D("0"))


def plan(**kwargs):
    return replace(
        OutcomeSignal(
            "BUY", D("100"), D("90"), D("110"), D("120"), None, T, T + 3 * STEP
        ),
        **kwargs,
    )


def bar(i, o, h, low, c=None):
    return OutcomeCandle(
        T + i * STEP,
        D(str(h)),
        D(str(low)),
        D(str(o)),
        D(str(c if c is not None else o)),
    )


def run(bars, *, sig=None, as_of=None, allocations=ALLOC, be="TP1", **kw):
    return evaluate_simulated_signal(
        sig or plan(),
        bars,
        as_of=as_of or T + len(bars) * STEP,
        allocations=allocations,
        breakeven_mode=be,
        **kw,
    )


def test_pending_then_expired_only_after_complete_window():
    bars = [bar(i, 105, 106, 104) for i in range(3)]
    assert run(bars, as_of=T + STEP).status == "PENDING"
    assert run(bars[:2], as_of=T + 3 * STEP).status == "DATA_UNAVAILABLE"
    assert run(bars).status == "EXPIRED"
    assert run(bars + [bar(3, 100, 105, 95)]).status == "EXPIRED"


def test_empty_and_incomplete_future_bar_are_not_expired():
    assert run([], as_of=T + STEP).status == "DATA_UNAVAILABLE"
    assert (
        run([bar(0, 100, 130, 89)], as_of=T + timedelta(seconds=5)).status == "PENDING"
    )


def test_pre_generation_or_post_expiry_touch_is_ambiguous():
    b = [bar(0, 100, 105, 95)]
    assert (
        run(b, sig=plan(generated_at=T + timedelta(seconds=10))).status == "AMBIGUOUS"
    )
    assert run(b, sig=plan(expires_at=T + timedelta(seconds=10))).status == "OPEN"
    late = [bar(0, 105, 106, 99)]
    assert (
        run(late, sig=plan(expires_at=T + timedelta(seconds=10))).status == "AMBIGUOUS"
    )


def test_m1_can_resolve_generation_bar():
    minute = timedelta(minutes=1)
    sig = plan(generated_at=T + minute, expires_at=T + 3 * minute)
    bars = [
        OutcomeCandle(T + minute, D("103"), D("99"), D("100"), D("102")),
        OutcomeCandle(T + 2 * minute, D("111"), D("104"), D("105"), D("110")),
        OutcomeCandle(T + 3 * minute, D("121"), D("111"), D("111"), D("120")),
    ]
    result = run(bars, sig=sig, as_of=T + 4 * minute, interval=minute)
    assert result.status == "CLOSED" and result.realized_r == D("1.6")


def test_entry_and_exit_inside_bar_and_sl_tp_are_uncertain():
    assert run([bar(0, 105, 111, 99)]).status == "AMBIGUOUS"
    r = run([bar(0, 100, 111, 89)])
    assert r.status == "AMBIGUOUS" and r.realized_r is None and r.closed_at is None


def test_two_targets_close_exactly_and_no_fictitious_tp():
    b = [bar(0, 100, 102, 99), bar(1, 105, 111, 104), bar(2, 111, 121, 109)]
    r = run(b)
    assert r.status == "CLOSED" and r.outcome == "WIN"
    assert [e.target for e in r.exits] == ["TP1", "TP2"]
    assert sum(e.allocation for e in r.exits) == D("1")
    assert r.realized_r == sum(e.realized_r for e in r.exits) == D("1.6")
    assert run(b) == r


def test_three_targets_be1_vs_be2_and_new_be_intrabar():
    s = plan(take_profit_3=D("130"))
    a = (D(".4"), D(".35"), D(".25"))
    b = [
        bar(0, 100, 101, 99),
        bar(1, 105, 111, 104),
        bar(2, 105, 108, 99),
        bar(3, 110, 131, 109),
    ]
    r = run(b, sig=s, allocations=a, be="TP1")
    assert r.realized_r == D(".4") and r.exits[-1].target == "BE"
    r = run(b, sig=s, allocations=a, be="TP2")
    assert r.realized_r == D("1.85")
    b[1] = bar(1, 105, 111, 99)
    assert run(b, sig=s, allocations=a, be="TP1").status == "AMBIGUOUS"
    b2 = [
        bar(0, 100, 102, 99),
        bar(1, 105, 111, 104),
        bar(2, 112, 121, 108),
        bar(3, 105, 109, 99),
    ]
    assert run(b2, sig=s, allocations=a, be="TP2").exits[-1].target == "BE"


def test_partial_then_missing_data_and_no_certain_aggregate():
    b = [bar(0, 100, 101, 99), bar(1, 105, 111, 104)]
    r = run(b, as_of=T + 3 * STEP)
    assert r.status == "DATA_UNAVAILABLE" and r.realized_r is None
    assert r.exits[0].allocation == D(".4")
    assert run(b).status == "OPEN"
    assert run(b).realized_r == D(".4")


def test_sell_bid_ask_and_gap_cost_reconciliation():
    s = plan(
        direction="SELL",
        stop_loss=D("110"),
        take_profit_1=D("90"),
        take_profit_2=D("80"),
    )
    b = [bar(0, 100, 101, 99), bar(1, 112, 113, 111)]
    costs = SimulationCosts(D(".2"), D(".1"), D(".01"))
    r = run(b, sig=s, costs=costs)
    assert r.status == "CLOSED" and r.exits[0].price == D("112.3")
    assert r.entry_price == D("99.9")
    assert r.realized_r == D("-1.25")  # gross -1.22R, slippage .02R, fee .01R
    assert r.realized_r == r.exits[0].gross_r - r.exits[0].cost_r


def test_buy_uses_ask_for_entry_and_bid_for_stop():
    r = run([bar(0, 99, 99.5, 98.9)], costs=SimulationCosts(spread=D("1")))
    assert r.status == "OPEN" and r.entry_price == D("100")


def test_trailing_only_uses_confirmed_prior_swing():
    s = plan(take_profit_3=D("140"))
    a = (D(".4"), D(".35"), D(".25"))
    b = [
        bar(0, 100, 102, 99),
        bar(1, 107, 111, 105),
        bar(2, 117, 121, 116),
        bar(3, 122, 125, 114),
        bar(4, 123, 127, 118),
        bar(5, 117, 120, 113),
    ]
    r = run(b, sig=s, allocations=a, be="TP2", trailing_after_tp2=True)
    assert r.status == "CLOSED" and r.exits[-1].target == "TRAIL"
    assert r.exits[-1].price == D("114")


@pytest.mark.parametrize(
    "alloc",
    [
        (D(".4"), D(".35"), D(".25")),
        (D("1.2"), D("-.2"), D("0")),
        (D("0"), D("1"), D("0")),
        (D("NaN"), D("1"), D("0")),
    ],
)
def test_invalid_allocations_rejected(alloc):
    with pytest.raises(ValueError):
        run([], allocations=alloc)


def test_bad_directional_stop_and_duplicate_data_rejected():
    with pytest.raises(ValueError):
        run([], sig=plan(stop_loss=D("101")))
    b = bar(0, 100, 102, 99)
    assert run([b, b]).status == "DATA_UNAVAILABLE"


def test_take_profit_plan_assigns_remainder_to_last_real_target():
    p = AdvancedTakeProfitEngine().calculate(
        direction="BUY", entry=D("100"), stop_loss=D("90"), atr=D("5")
    )
    assert p.take_profit_3 is None and p.partial_tp_allocations == ALLOC
    assert not p.trailing_after_tp2


def metadata():
    return {
        "partial_tp_allocations": [".4", ".6", "0"],
        "breakeven_mode": "TP1",
        "simulation_plan": {
            "version": VERSION,
            "entry_type": "PRICE_TOUCH",
            "quote_model": "BID_FIXED_SPREAD_ESTIMATE",
            "spread_price": "0",
            "slippage_price_per_fill": "0",
            "commission_r_round_trip": "0",
            "swap_r_per_day": None,
            "risk_usd": "500",
            "trailing": "NONE",
        },
    }


def test_transaction_rollback_idempotence_and_protect_legacy(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        symbol = Symbol(
            canonical_name="XAUUSD",
            broker_symbol="XAUUSD",
            instrument_type="metal",
            active=True,
        )
        strategy = Strategy(name="test", version="1", configuration={}, active=True)
        db.add_all([symbol, strategy])
        db.flush()
        for key, meta in [("new", metadata()), ("old", {})]:
            s = Signal(
                symbol_id=symbol.id,
                strategy_id=strategy.id,
                idempotency_key=key,
                timeframe="M15",
                direction="BUY",
                status="SENT",
                entry_min=D("100"),
                entry_max=D("100"),
                stop_loss=D("90"),
                take_profit=D("120"),
                take_profit_1=D("110"),
                take_profit_2=D("120"),
                generated_at=T,
                expires_at=T + 3 * STEP,
                risk_reward=D("2"),
                performance_metadata=meta,
            )
            db.add(s)
            db.flush()
            if key == "old":
                old = PerformanceTrade(
                    signal_id=s.id, source="SIMULATED", status="OPEN", outcome="OPEN"
                )
                db.add(old)
        for b in [bar(0, 100, 102, 99), bar(1, 105, 111, 104), bar(2, 111, 121, 109)]:
            db.add(
                MarketCandle(
                    symbol_id=symbol.id,
                    timeframe="M15",
                    open_time=b.timestamp,
                    open=b.open,
                    high=b.high,
                    low=b.low,
                    close=b.close,
                    tick_volume=1,
                    is_complete=True,
                )
            )
        db.commit()
        assert evaluate_expired_signals(db, now=T + 3 * STEP) == 1
        assert len(db.scalars(select(TradeExit)).all()) == 2
        db.rollback()
        assert len(db.scalars(select(PerformanceTrade)).all()) == 1
        assert not db.scalars(select(TradeExit)).all()
        assert evaluate_expired_signals(db, now=T + 3 * STEP) == 1
        db.commit()
        trades = db.scalars(select(PerformanceTrade)).all()
        assert len(trades) == 2 and {t.status for t in trades} == {"OPEN", "CLOSED"}
        closed = next(t for t in trades if t.status == "CLOSED")
        assert closed.realized_r == D("1.6") and closed.realized_pnl == D("800")
        ids = {e.id for e in db.scalars(select(TradeExit)).all()}
        assert evaluate_expired_signals(db, now=T + 3 * STEP) == 0
        assert {e.id for e in db.scalars(select(TradeExit)).all()} == ids
    _dashboard_cache.clear()
    monkeypatch.setattr("app.api.dashboard._dashboard_session", lambda: Session(engine))
    current = list_performance_trades(source="SIMULATED", simulation_version=VERSION)
    assert len(current) == 1 and current[0].take_profit_3 is None
    assert current[0].tp3_hit == "NOT APPLICABLE" and current[0].realized_pnl == D(
        "800"
    )
    assert current[0].simulation_version == VERSION
    legacy = list_performance_trades(source="SIMULATED", simulation_version="legacy")
    assert len(legacy) == 1 and legacy[0].status == "OPEN"
    summary = get_performance(days=365, source="SIMULATED", simulation_version=VERSION)
    assert summary.total_entered == 1 and summary.simulation_versions == {VERSION: 1}
    _dashboard_cache.clear()
