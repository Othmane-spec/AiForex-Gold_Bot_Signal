"""SQLAlchemy-backed signal lifecycle integration tests."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database.models.base import Base
from app.database.models.entities import Signal, TradeOutcome, UserExecution
from app.database.repositories import StrategyRepository, SymbolRepository
from app.signals.lifecycle import SignalLifecycleService
from app.signals.repository import SqlAlchemySignalStore
from app.signals.state import SignalLifecycleError, SignalStatus


def _signal(session: Session) -> Signal:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    symbol = SymbolRepository(session).upsert_mapping("XAUUSD", "XAUUSDm", "metal")
    strategy = StrategyRepository(session).create("trend_pullback", "1.0.0", {})
    signal = Signal(
        symbol_id=symbol.id,
        strategy_id=strategy.id,
        timeframe="M15",
        direction="BUY",
        status=SignalStatus.SENT.value,
        idempotency_key=str(uuid4()),
        entry_min=Decimal("2000"),
        entry_max=Decimal("2001"),
        stop_loss=Decimal("1990"),
        take_profit=Decimal("2020"),
        risk_reward=Decimal("2"),
        confidence=None,
        generated_at=now,
        expires_at=now + timedelta(hours=1),
    )
    session.add(signal)
    session.flush()
    return signal


def test_sqlalchemy_store_persists_manual_execution_and_outcome() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        signal = _signal(session)
        lifecycle = SignalLifecycleService(
            SqlAlchemySignalStore(session),
            now=lambda: datetime(2026, 1, 1, 0, 1, tzinfo=UTC),
            allowed_actor_ids=frozenset({"telegram:42"}),
        )
        lifecycle.accept(signal.id, "telegram:42")
        lifecycle.confirm_execution(
            signal.id,
            "telegram:42",
            Decimal("2000.5"),
            Decimal("0.5"),
            "ticket-42",
        )
        lifecycle.report_closed(
            signal.id,
            "telegram:42",
            Decimal("2010"),
            Decimal("50"),
            Decimal("2"),
            "WIN",
        )
        session.commit()

        stored = session.get(Signal, signal.id)
        execution = session.scalar(select(UserExecution))
        outcome = session.scalar(select(TradeOutcome))
        assert stored is not None
        assert stored.status == SignalStatus.CLOSE_REPORTED.value
        assert execution is not None and execution.broker_ticket is None
        assert execution.status == "UNMATCHED"
        assert execution.execution_metadata["reported_ticket"] == "ticket-42"
        assert execution.execution_metadata["close_report"]["label"] == "WIN"
        assert outcome is None


def test_manual_execution_and_closure_are_idempotent() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        signal = _signal(session)
        lifecycle = SignalLifecycleService(
            SqlAlchemySignalStore(session),
            now=lambda: datetime(2026, 1, 1, 0, 1, tzinfo=UTC),
        )
        lifecycle.accept(signal.id, "42")
        lifecycle.confirm_execution(signal.id, "42", Decimal("2000"), Decimal("1"))
        lifecycle.confirm_execution(signal.id, "42", Decimal("2000"), Decimal("1"))
        lifecycle.report_closed(
            signal.id, "42", Decimal("2010"), Decimal("10"), Decimal("1"), "WIN"
        )
        lifecycle.report_closed(
            signal.id, "42", Decimal("2010"), Decimal("10"), Decimal("1"), "WIN"
        )

        assert len(session.scalars(select(UserExecution)).all()) == 1
        assert len(session.scalars(select(TradeOutcome)).all()) == 0


def test_unauthorized_actor_is_rejected_before_state_change() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        signal = _signal(session)
        lifecycle = SignalLifecycleService(
            SqlAlchemySignalStore(session), allowed_actor_ids=frozenset({"42"})
        )

        with pytest.raises(SignalLifecycleError, match="not authorized"):
            lifecycle.accept(signal.id, "7")

        assert signal.status == SignalStatus.SENT.value
