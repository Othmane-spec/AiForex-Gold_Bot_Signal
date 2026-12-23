"""Controlled account/position reconciliation, only synthetic broker evidence."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal as D
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database.models.base import Base
from app.database.models.entities import (
    NotificationDelivery,
    PerformanceTrade,
    Signal,
    Strategy,
    Symbol,
    TradeOutcome,
    UserExecution,
)
from app.market_data.mt5_connector import MetaTrader5Connector
from app.performance.broker_history import (
    BrokerClaim,
    BrokerDeal,
    DealClock,
    PositionEvidence,
    UnmatchedPosition,
    account_key,
    position_key,
    reconcile_position,
)
from app.performance.mt5_sync import sync_closed_mt5_trades
from app.signals.lifecycle import SignalLifecycleService
from app.signals.repository import SqlAlchemySignalStore, expire_due_signals
from app.signals.state import SignalLifecycleError, SignalStatus
from app.telegram.authorization import TelegramAuthorization
from app.telegram.callbacks import parse_position_details
from app.telegram.delivery import NotificationDeliveryManager, NotificationTask
from app.telegram.lifecycle_notifier import TradeLifecycleNotifier

T = datetime(2026, 12, 15, 12, tzinfo=UTC)
ACCOUNT = account_key("Demo-A", "123")
OTHER = account_key("Demo-B", "123")
CLAIM = BrokerClaim(ACCOUNT, "42", T, D("2000"), D("1"), D("1000"), "USD")


def deal(
    ticket,
    kind,
    minute,
    volume,
    price,
    *,
    side=None,
    pnl="0",
    commission="0",
    swap="0",
    fee="0",
):
    return BrokerDeal(
        str(ticket),
        str(ticket + 100),
        "42",
        "XAUUSDm",
        side or ("BUY" if kind == "IN" else "SELL"),
        kind,
        T + timedelta(minutes=minute),
        D(volume),
        D(price),
        D(pnl),
        D(commission),
        D(swap),
        D(fee),
    )


IN1 = deal(1, "IN", 0, ".4", "2000", commission="-2")
IN2 = deal(2, "IN", 1, ".6", "2000", commission="-3")
OUT1 = deal(3, "OUT", 60, ".4", "2010", pnl="400", commission="-2", fee="-1")
OUT2 = deal(
    4, "OUT_BY", 120, ".6", "1995", pnl="-300", commission="-3", swap="-4", fee="-1"
)


def evidence(deals=(IN1, IN2, OUT1, OUT2), volume="0", **kwargs):
    active = D(volume) > 0
    e = PositionEvidence(
        ACCOUNT,
        "USD",
        True,
        "42",
        tuple(deals),
        D(volume),
        "BUY" if active else None,
        "XAUUSDm" if active else None,
        T + timedelta(hours=3),
        "synthetic qualified UTC",
        True,
    )
    return replace(e, **kwargs)


def run(e=None, claim=CLAIM, symbol="XAUUSDm", direction="BUY"):
    return reconcile_position(
        claim,
        e or evidence(),
        symbol=symbol,
        direction=direction,
        signal_generated_at=T - timedelta(minutes=1),
        signal_expires_at=T + timedelta(minutes=30),
    )


def test_partial_then_full_deals_net_and_r():
    p = run(evidence((IN1, IN2, OUT1), ".6"))
    assert p.status == "OPEN" and p.closed_at is None and p.remaining == D(".6")
    assert p.net_pnl == D("392")
    result = run()
    assert result.status == "CLOSED" and result.remaining == 0
    assert result.entry_price == D("2000") and result.exit_price == D("2001")
    assert result.net_pnl == D("84") and result.realized_r == D(".084")
    assert result.net_pnl == sum(d.net for d in result.deals)
    assert result.closed_at == OUT2.occurred_at
    assert run(evidence(tuple(reversed(evidence().deals)))) == result


@pytest.mark.parametrize(
    "bad",
    [
        evidence(account_key=OTHER),
        evidence(position_id="43"),
        evidence(currency="EUR"),
        evidence((), "0"),
        evidence((OUT1, OUT2), "0"),
        evidence((IN1, IN2, OUT1), "0"),
        evidence((IN1, IN2, OUT1, OUT2), ".6"),
        evidence((IN1, IN2, OUT1, OUT1, OUT2), "0"),
        evidence((IN1, IN2, replace(OUT1, entry="INOUT"), OUT2), "0"),
        evidence((IN1, IN2, OUT1, OUT2, deal(5, "IN", 121, "1", "2000")), "1"),
        evidence((IN1, IN2, OUT1, OUT2), "0", full_history=False),
        evidence((IN1, IN2, OUT1, OUT2), "0", clock_proof=""),
        evidence((replace(IN1, symbol="XAUUSD"), IN2, OUT1, OUT2)),
    ],
)
def test_incomplete_or_ambiguous_evidence_never_closes(bad):
    with pytest.raises(UnmatchedPosition):
        run(bad)


def test_different_accounts_allow_same_raw_position_id_but_not_same_scope():
    assert position_key(ACCOUNT, "42") != position_key(OTHER, "42")
    assert len(position_key(ACCOUNT, "42")) == 64
    with pytest.raises(UnmatchedPosition):
        run(claim=replace(CLAIM, volume=D(".9")))
    with pytest.raises(UnmatchedPosition):
        run(claim=replace(CLAIM, opened_at=T - timedelta(minutes=2)))
    with pytest.raises(UnmatchedPosition):
        run(claim=replace(CLAIM, entry_price=D("2000.01")))


def test_sell_and_closed_by():
    deals = tuple(
        replace(d, direction="SELL" if d.entry == "IN" else "BUY")
        for d in evidence().deals
    )
    assert run(evidence(deals), direction="SELL").status == "CLOSED"


def test_fixed_clock_is_bounded_and_adapter_reads_by_position():
    offset = 2
    clock = DealClock(
        ACCOUNT,
        offset,
        T - timedelta(days=1),
        T + timedelta(days=1),
        "verified example",
    )
    raw = [
        SimpleNamespace(
            ticket=int(d.ticket),
            order=int(d.order),
            position_id=int(d.position_id),
            symbol=d.symbol,
            type=0 if d.direction == "BUY" else 1,
            entry={"IN": 0, "OUT": 1, "OUT_BY": 3}[d.entry],
            time=int(d.occurred_at.timestamp()) + 7200,
            time_msc=(int(d.occurred_at.timestamp()) + 7200) * 1000,
            volume=float(d.volume),
            price=float(d.price),
            profit=float(d.profit),
            commission=float(d.commission),
            swap=float(d.swap),
            fee=float(d.fee),
        )
        for d in evidence().deals
    ]
    calls = []

    def history(**kw):
        calls.append(kw)
        return raw

    connector = MetaTrader5Connector(deal_clock=clock)
    connector._connected = True
    connector._mt5 = SimpleNamespace(
        terminal_info=lambda: SimpleNamespace(connected=True),
        account_info=lambda: SimpleNamespace(
            server="Demo-A", login=123, currency="USD", trade_mode=0
        ),
        ACCOUNT_TRADE_MODE_DEMO=0,
        positions_get=lambda: [],
        history_deals_get=history,
        DEAL_TYPE_BUY=0,
        DEAL_TYPE_SELL=1,
        DEAL_ENTRY_IN=0,
        DEAL_ENTRY_OUT=1,
        DEAL_ENTRY_INOUT=2,
        DEAL_ENTRY_OUT_BY=3,
        POSITION_TYPE_BUY=0,
        POSITION_TYPE_SELL=1,
    )
    observed = connector.get_position_evidence(ACCOUNT, "42")
    assert calls == [{"position": 42}]
    assert observed.demo and run(observed).net_pnl == D("84")
    with pytest.raises(UnmatchedPosition):
        clock.normalize(int((T + timedelta(days=3)).timestamp()) * 1000)
    with pytest.raises(UnmatchedPosition):
        connector.get_position_evidence(OTHER, "42")
    assert len(calls) == 1


def make_signal(session):
    symbol = session.scalar(select(Symbol))
    strategy = session.scalar(select(Strategy))
    if symbol is None:
        symbol = Symbol(
            canonical_name="XAUUSD",
            broker_symbol="XAUUSDm",
            instrument_type="metal",
            active=True,
        )
        strategy = Strategy(name="test", version="1", configuration={}, active=True)
        session.add_all([symbol, strategy])
        session.flush()
    s = Signal(
        symbol_id=symbol.id,
        strategy_id=strategy.id,
        idempotency_key=str(uuid4()),
        timeframe="M15",
        direction="BUY",
        status="SENT",
        entry_min=D("1999"),
        entry_max=D("2000"),
        stop_loss=D("1990"),
        take_profit=D("2020"),
        risk_reward=D("2"),
        generated_at=T - timedelta(minutes=1),
        expires_at=T + timedelta(minutes=30),
        performance_metadata={"simulation_plan": {"version": "causal-v2"}},
    )
    session.add(s)
    session.flush()
    return s


class Gateway:
    def __init__(self, sample):
        self.sample = sample
        self.calls = 0

    def get_position_evidence(self, account, position_id):
        assert (account, position_id) == (ACCOUNT, "42")
        self.calls += 1
        return self.sample


def lifecycle(db, now=T + timedelta(minutes=2)):
    return SignalLifecycleService(
        SqlAlchemySignalStore(db),
        now=lambda: now,
        allowed_actor_ids=frozenset({"42", "7"}),
    )


def test_transactional_close_report_partial_then_full_idempotent_after_restart(
    monkeypatch,
):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        s = make_signal(db)
        sid = s.id
        svc = lifecycle(db)
        svc.accept(sid, "42")
        svc.confirm_execution(sid, "42")
        assert db.scalar(select(PerformanceTrade)).status == "UNMATCHED"
        svc.bind_execution(sid, "42", CLAIM)
        svc.bind_execution(sid, "42", CLAIM)
        assert len(db.scalars(select(UserExecution)).all()) == 1
        db.commit()
    with Session(engine) as db:
        svc = lifecycle(db, T + timedelta(hours=2))
        svc.report_closed(sid, "42", D("2001"), D("150"), D(".15"), "WIN")
        assert db.get(Signal, sid).status == "CLOSE_REPORTED"
        assert db.scalar(select(TradeOutcome)) is None
        db.commit()
        partial = Gateway(evidence((IN1, IN2, OUT1), ".6"))
        assert sync_closed_mt5_trades(db, partial, now=T + timedelta(hours=3)) == 1
        assert db.scalar(select(PerformanceTrade)).status == "OPEN"
        assert db.scalar(select(TradeOutcome)) is None
        db.commit()
        full = Gateway(evidence())
        assert sync_closed_mt5_trades(db, full, now=T + timedelta(hours=3)) == 1
        assert db.scalar(select(TradeOutcome)).pnl == D("84")
        db.rollback()
    with Session(engine) as db:
        assert db.scalar(select(PerformanceTrade)).status == "OPEN"
        assert db.scalar(select(TradeOutcome)) is None
        assert (
            sync_closed_mt5_trades(db, Gateway(evidence()), now=T + timedelta(hours=3))
            == 1
        )
        db.commit()
        assert (
            sync_closed_mt5_trades(db, Gateway(evidence()), now=T + timedelta(hours=3))
            == 0
        )
        trade = db.scalar(select(PerformanceTrade))
        assert (
            trade.status == "CLOSED"
            and trade.realized_pnl == D("84")
            and trade.realized_r == D(".084")
        )
        assert len(trade.performance_metadata["deals"]) == 4
        assert db.get(Signal, sid).status == "CLOSED"
        assert len(db.scalars(select(TradeOutcome)).all()) == 1
        assert (
            db.scalar(select(UserExecution)).execution_metadata["close_report"]["pnl"]
            == "150"
        )

    from app.api.dashboard import _dashboard_cache, list_performance_trades

    _dashboard_cache.clear()
    monkeypatch.setattr("app.api.dashboard._dashboard_session", lambda: Session(engine))
    rows = list_performance_trades(source="ACTUAL")
    assert len(rows) == 1 and rows[0].reconciliation_status == "MATCHED"
    assert rows[0].realized_pnl == D("84") and rows[0].broker_deal_count == 4


def test_duplicate_claim_and_actor_conflict_and_expiry():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        first, second = make_signal(db), make_signal(db)
        svc = lifecycle(db)
        svc.accept(first.id, "42")
        with pytest.raises(SignalLifecycleError, match="owned"):
            svc.bind_execution(first.id, "7", CLAIM)
        svc.bind_execution(first.id, "42", CLAIM)
        svc.accept(second.id, "42")
        with pytest.raises(SignalLifecycleError, match="already claimed"):
            svc.bind_execution(second.id, "42", CLAIM)
        with pytest.raises(SignalLifecycleError, match="expiry not reached"):
            svc.expire(second.id)
        assert expire_due_signals(db, T + timedelta(hours=1)) == 1
        assert second.status == SignalStatus.EXPIRED.value
        assert first.status == SignalStatus.EXECUTION_CONFIRMED.value
        with pytest.raises(SignalLifecycleError):
            svc.cancel(first.id, "42")


def test_missing_broker_evidence_remains_unmatched_with_no_fabricated_pnl():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        s = make_signal(db)
        svc = lifecycle(db)
        svc.accept(s.id, "42")
        svc.bind_execution(s.id, "42", CLAIM)
        empty = Gateway(evidence((), "0"))
        sync_closed_mt5_trades(db, empty, now=T + timedelta(hours=3))
        p = db.scalar(select(PerformanceTrade))
        assert (
            p.status == "UNMATCHED" and p.realized_pnl is None and p.closed_at is None
        )
        assert db.scalar(select(TradeOutcome)) is None


def test_explicit_position_parser_survives_bot_restart():
    uid = uuid4()
    sid, claim = parse_position_details(
        f"{uid} {ACCOUNT} 42 {T.isoformat()} 2000 1 1000 USD"
    )
    assert sid == uid and claim == CLAIM


def test_actual_notifications_deduplicated_after_commit_and_old_signal():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    sender = Mock()
    sender.send_message.return_value = 1001
    manager = NotificationDeliveryManager(
        sender, TelegramAuthorization({42}), sleeper=lambda _: None
    )
    with Session(engine) as db:
        signal = make_signal(db)
        svc = lifecycle(db)
        svc.accept(signal.id, "42")
        svc.bind_execution(signal.id, "42", CLAIM)
        manager.deliver(
            db,
            NotificationTask(
                event_key=f"new:{signal.id}:42",
                event_type="NEW_SIGNAL",
                chat_id=42,
                html_text="test",
                buttons=(),
                signal_id=signal.id,
                include_logo=False,
            ),
        )
        sync_closed_mt5_trades(db, Gateway(evidence()), now=T + timedelta(hours=3))
        db.commit()
    with Session(engine) as db:
        notifier = TradeLifecycleNotifier(manager, (42,))
        assert notifier.process_pending(db, now=T + timedelta(days=3)) == 3
        rows = db.scalars(
            select(NotificationDelivery).where(
                NotificationDelivery.event_key.like("broker:%")
            )
        ).all()
        assert {r.event_type for r in rows} == {"BROKER_EXIT", "BROKER_POSITION_CLOSED"}
        assert all(r.status == "SENT" and r.reply_to_message_id == 1001 for r in rows)
        db.commit()
    with Session(engine) as db:
        assert (
            TradeLifecycleNotifier(manager, (42,)).process_pending(
                db, now=T + timedelta(days=4)
            )
            == 0
        )
    assert sender.send_message.call_count == 4
