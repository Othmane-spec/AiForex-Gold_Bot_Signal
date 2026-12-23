"""Phase 4 numeric and account risk regression tests, no terminal or network."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.models.base import Base
from app.database.models.entities import (
    RiskAssessment,
    Signal,
    Strategy,
    Symbol,
    SystemEvent,
)
from app.market_data.types import SymbolSpecification
from app.risk.plan import plan_risk, round_price
from app.risk.position_sizing import calculate_position_size
from app.risk.risk_engine import RiskEngine
from app.risk.state_tracker import (
    AccountDayReference,
    account_drawdown,
    compute_portfolio_risk_snapshot,
)
from app.risk.types import RiskContext

T = datetime(2026, 12, 22, 12, tzinfo=UTC)
SPEC = SymbolSpecification(
    "XAUUSDm",
    D(".01"),
    D(".01"),
    D("1"),
    D("100"),
    D(".01"),
    D("100"),
    D(".01"),
    "USD",
    D("1"),
    D("1"),
    10,
    D("10"),
    T,
)


def context(**overrides):
    base = RiskContext(
        direction="BUY",
        entry_price=D("2000"),
        stop_loss=D("1990"),
        take_profit=D("2020"),
        account_equity=D("10000"),
        risk_per_trade=D(".005"),
        max_risk_per_trade=D(".01"),
        min_risk_reward=D("2"),
        simultaneous_trades=0,
        max_simultaneous_trades=2,
        daily_drawdown=D("0"),
        max_daily_drawdown=D(".02"),
        spread=D(".3"),
        max_spread=D(".6"),
        symbol_specification=SPEC,
        targets=(D("2010"), D("2020"), None),
        allocations=(D(".4"), D(".6"), D("0")),
        breakeven_mode="TP2",
        rr_basis="NET_WEIGHTED",
        commission_per_lot=D("7"),
        slippage=D(".2"),
        include_spread_in_sizing=True,
    )
    return replace(base, **overrides)


def test_current_plan_fails_user_approved_net_weighted_threshold():
    result = RiskEngine().assess(context())
    assert not result.accepted and result.risk_reward == D("2")
    assert result.plan is not None
    p = result.plan
    assert p.gross_weighted_r == D("1.6")
    assert p.net_weighted_r == D("1.553")
    assert p.full_stop_net_r == D("-1.047")
    assert p.net_weighted_rr == D("1.553") / D("1.047")
    assert p.partial_then_stop_net_r == (D("-.247"),)
    assert "net weighted risk/reward is below configured minimum" in result.reasons


@pytest.mark.parametrize(
    "direction,stop,targets",
    [
        ("BUY", D("1990"), (D("2030"), D("2040"), None)),
        ("SELL", D("2010"), (D("1970"), D("1960"), None)),
    ],
)
def test_independent_broker_margin_and_stop_risk(direction, stop, targets):
    calls = []

    def estimate(side, volume, entry, sl):
        calls.append((side, volume, entry, sl))
        # Independent CFD quote-currency arithmetic: 100 ounces per lot.
        return abs(entry - sl) * volume * D("100"), D("80")

    result = RiskEngine().assess(
        context(
            direction=direction,
            stop_loss=stop,
            take_profit=targets[1],
            targets=targets,
            account_equity=D("20000"),
            require_broker_checks=True,
            broker_estimate=estimate,
            margin_free=D("1000"),
        )
    )
    assert result.accepted
    assert result.position_size == D(".05") and result.monetary_risk == D("53.85")
    assert result.broker_stop_loss_money == D("50") and result.broker_margin == D("80")
    assert len(calls) == 1
    assert result.plan.net_weighted_rr > D("2")


@pytest.mark.parametrize(
    "changes,reason",
    [
        (
            {"take_profit": D("2040"), "targets": (D("2030"), D("2040"), D("2050"))},
            "final target differs",
        ),
        (
            {
                "take_profit": D("2040"),
                "targets": (D("2030"), D("2040"), None),
                "allocations": (D(".4"), D(".5"), D(".1")),
            },
            "absent target",
        ),
        ({"spread": D("-1")}, "negative input"),
        ({"entry_price": D("NaN")}, "non-finite"),
        ({"stop_loss": D("-1")}, "prices must be positive"),
        ({"entry_price": D("2000.001")}, "tick grid"),
        ({"daily_drawdown": D(".02")}, "daily drawdown limit"),
        ({"daily_risk_allocated": D(".016")}, "daily risk budget"),
        ({"news_blackout": True}, "news blackout"),
        ({"prices_are_stale": True}, "stale"),
        ({"cooldown_active": True}, "cooldown"),
        ({"entry_min": D("1989"), "entry_max": D("2000")}, "stop intersects"),
    ],
)
def test_fail_closed_limits(changes, reason):
    result = RiskEngine().assess(context(**changes))
    assert not result.accepted
    assert any(reason in r for r in result.reasons)


def test_margin_tick_discrepancy_and_missing_reference_block():
    base = context(
        take_profit=D("2040"),
        targets=(D("2030"), D("2040"), None),
        account_equity=D("20000"),
        require_broker_checks=True,
        margin_free=D("100"),
        broker_estimate=lambda *_: (D("50"), D("100")),
    )
    assert "insufficient free margin" in RiskEngine().assess(base).reasons
    assert (
        "broker and internal stop-loss estimates disagree"
        in RiskEngine()
        .assess(replace(base, broker_estimate=lambda *_: (D("400"), D("10"))))
        .reasons
    )
    assert (
        "broker margin or stop-loss estimate unavailable"
        in RiskEngine().assess(replace(base, broker_estimate=None)).reasons
    )
    assert (
        "qualified account day reference/cash flow unavailable"
        in RiskEngine()
        .assess(
            replace(
                base,
                portfolio_reasons=(
                    "qualified account day reference/cash flow unavailable",
                ),
            )
        )
        .reasons
    )
    assert (
        "live signal policy requires net weighted RR"
        in RiskEngine().assess(replace(base, rr_basis="FINAL_TARGET")).reasons
    )


def test_volume_limit_floor_and_currency_rounding():
    spec = replace(SPEC, volume_max=D(".037"), volume_limit=D(".035"))
    v, risk = calculate_position_size(D("10000"), D(".005"), D("2000"), D("1990"), spec)
    assert v == D(".03") and risk == D("30.00")
    # An account whose tick value is denominated in another currency remains
    # in that currency, not silently multiplied by a USD gold contract.
    eur_spec = replace(
        SPEC, tick_value=D(".92"), tick_value_profit=D(".91"), tick_value_loss=D(".92")
    )
    v, risk = calculate_position_size(
        D("10000"), D(".005"), D("2000"), D("1990"), eur_spec
    )
    assert v == D(".05") and risk == D("46.00")
    assert round_price(D("2000.011"), D(".01"), up=True) == D("2000.02")


def test_partial_lots_cannot_be_rounded_into_a_different_plan():
    with pytest.raises(ValueError, match="exact minimum-lot partial exits"):
        calculate_position_size(
            D("10000"),
            D(".005"),
            D("2000"),
            D("1990"),
            SPEC,
            commission_per_lot=D("7"),
            allocations=(D(".4"), D(".6")),
        )


def test_breakeven_partial_and_asymmetric_tick_values():
    p = plan_risk(
        direction="SELL",
        entry=D("2000"),
        stop=D("2010"),
        targets=(D("1990"), D("1980")),
        allocations=(D(".4"), D(".6")),
        slippage=D(".2"),
        commission_r=D(".007"),
        breakeven_mode="TP1",
    )
    assert p.partial_then_stop_net_r == (D(".353"),)
    other = plan_risk(
        direction="BUY",
        entry=D("2000"),
        stop=D("1990"),
        targets=(D("2010"), D("2020")),
        allocations=(D(".4"), D(".6")),
        slippage=D("0"),
        commission_r=D("0"),
        breakeven_mode="NONE",
        reward_to_loss_tick_ratio=D(".9"),
    )
    assert other.gross_weighted_r == D("1.44")


def test_drawdown_reference_cashflows_and_floating():
    ref = AccountDayReference(
        "acct", "USD", T.replace(hour=0), D("10000"), D("500"), T, "test", 0
    )
    assert account_drawdown(D("10200"), ref) == D(".03")
    assert account_drawdown(D("10500"), ref) == D("0")
    assert account_drawdown(D("9500"), replace(ref, net_cashflow=D("-500"))) == D("0")


def test_persistent_reservations_account_exposure_and_missing_evidence():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        symbol = Symbol(
            canonical_name="XAUUSD",
            broker_symbol="XAUUSDm",
            instrument_type="metal",
            active=True,
        )
        strategy = Strategy(name="test", version="1", configuration={}, active=True)
        db.add_all([symbol, strategy])
        db.flush()
        for status, expiry, fraction in [
            ("SENT", T + timedelta(minutes=20), D(".006")),
            ("SENT", T - timedelta(minutes=1), D(".009")),
            ("CANCELLED", T + timedelta(minutes=20), D(".009")),
            ("CLOSED", T - timedelta(minutes=1), D(".004")),
        ]:
            s = Signal(
                symbol_id=symbol.id,
                strategy_id=strategy.id,
                idempotency_key=str(uuid4()),
                timeframe="M15",
                direction="BUY",
                status=status,
                entry_min=D("2000"),
                entry_max=D("2000"),
                stop_loss=D("1990"),
                take_profit=D("2040"),
                risk_reward=D("4"),
                generated_at=T - timedelta(hours=1),
                expires_at=expiry,
            )
            db.add(s)
            db.flush()
            db.add(
                RiskAssessment(
                    signal_id=s.id,
                    decision="APPROVED",
                    risk_per_trade=fraction,
                    reasons=[],
                    assessed_at=s.generated_at,
                )
            )
        db.flush()
        args = dict(
            account_equity=D("10200"),
            account_balance=D("10500"),
            broker_open_positions=0,
            account_key="acct",
            currency="USD",
            pending_orders=0,
            require_qualified_account=True,
            now=T,
        )
        snapshot = compute_portfolio_risk_snapshot(db, **args)
        assert snapshot.reserved_signals == 1 and snapshot.daily_risk_allocated == D(
            ".010"
        )
        assert snapshot.daily_drawdown == D(".02")
        assert snapshot.reasons
        db.add(
            SystemEvent(
                event_type="RISK_ACCOUNT_DAY_REFERENCE_V4",
                severity="INFO",
                message="isolated synthetic fixture",
                occurred_at=T,
                event_metadata={
                    "account_key": "acct",
                    "currency": "USD",
                    "source": "BROKER_ACCOUNT_HISTORY_VERIFIED",
                    "day_start": T.replace(hour=0).isoformat(),
                    "equity_at_start": "10000",
                    "net_cashflow": "500",
                    "observed_at": T.isoformat(),
                    "proof": "fixture",
                    "losses": 3,
                    "cooldown_until": (T + timedelta(minutes=10)).isoformat(),
                },
            )
        )
        db.flush()
        snapshot = compute_portfolio_risk_snapshot(db, **args)
        assert snapshot.daily_drawdown == D(".03")
        assert snapshot.cooldown_active and snapshot.consecutive_losses == 3
        assert snapshot.simultaneous_trades == 1 and not snapshot.reasons
        assert (
            "existing broker exposure not fully risk-qualified"
            in compute_portfolio_risk_snapshot(
                db, **(args | {"broker_open_positions": 1})
            ).reasons
        )
        assert compute_portfolio_risk_snapshot(
            db, **(args | {"now": T + timedelta(minutes=3)})
        ).reasons


def test_flat_demo_reference_and_estimates_without_connecting_terminal():
    from types import SimpleNamespace
    from unittest.mock import Mock

    from app.market_data.mt5_connector import MetaTrader5Connector
    from app.performance.broker_history import account_key

    now = datetime.now(UTC)
    info = SimpleNamespace(
        server="Demo-TEST",
        login=101,
        currency="USD",
        trade_mode=0,
        balance=100000,
        equity=100000,
        margin_free=100000,
        credit=0,
        currency_digits=2,
    )
    funding = SimpleNamespace(
        type=2,
        position_id=0,
        time=int((now - timedelta(days=8)).timestamp()),
        profit=100000,
        commission=0,
        swap=0,
        fee=0,
        ticket=123,
    )
    mt = SimpleNamespace(
        terminal_info=lambda: SimpleNamespace(connected=True),
        account_info=lambda: info,
        ACCOUNT_TRADE_MODE_DEMO=0,
        positions_total=lambda: 0,
        orders_total=lambda: 0,
        history_deals_get=Mock(return_value=[funding]),
        history_deals_total=lambda *_: 1,
        DEAL_TYPE_BALANCE=2,
        ORDER_TYPE_BUY=0,
        ORDER_TYPE_SELL=1,
        order_calc_profit=Mock(return_value=-50),
        order_calc_margin=Mock(return_value=80),
    )
    connector = MetaTrader5Connector()
    connector._connected = True
    connector._mt5 = mt
    key = account_key("Demo-TEST", "101")
    ref = connector.get_flat_demo_day_reference(key)
    assert (
        ref is not None and ref.equity_at_start == D("100000") and ref.net_cashflow == 0
    )
    assert account_drawdown(D("100000"), ref) == 0
    assert connector.estimate_position_risk(
        "XAUUSD", key, "BUY", D(".05"), D("2000"), D("1990")
    ) == (D("50"), D("80"))
    mt.history_deals_get.return_value = [funding, funding]
    assert connector.get_flat_demo_day_reference(key) is None
    assert mt.order_calc_profit.call_count == 1
    assert mt.order_calc_margin.call_count == 1


def test_default_strict_rule_cannot_pass_two_target_structural_maximum():
    p = plan_risk(
        direction="BUY",
        entry=D("2000"),
        stop=D("1990"),
        targets=(D("2012"), D("2025")),
        allocations=(D(".4"), D(".6")),
        slippage=D("0"),
        commission_r=D("0"),
        breakeven_mode="TP2",
    )
    assert p.gross_weighted_r == D("1.98") and p.net_weighted_rr < D("2")


def test_transactional_reservation_lock_contention_fails_without_waiting():
    from types import SimpleNamespace
    from unittest.mock import Mock

    from app.risk.state_tracker import lock_risk_reservations

    session = Mock()
    session.get_bind.return_value = SimpleNamespace(
        dialect=SimpleNamespace(name="postgresql")
    )
    session.scalar.return_value = False
    assert not lock_risk_reservations(session)
    assert "pg_try_advisory_xact_lock" in str(session.scalar.call_args.args[0])
    session.scalar.return_value = True
    assert lock_risk_reservations(session)
    session.commit.assert_not_called()
