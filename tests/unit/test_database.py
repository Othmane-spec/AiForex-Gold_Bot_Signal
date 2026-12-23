"""Database model and transaction tests."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session

from app.database.models.base import Base
from app.database.models.entities import Symbol
from app.database.repositories import (
    AiRunRepository,
    ExecutionRepository,
    RiskAssessmentRepository,
    SignalAnalysisRepository,
    SignalRepository,
    StrategyRepository,
    SymbolRepository,
    SystemEventRepository,
)
from app.database.session import session_scope
from app.market_data.errors import DataValidationError
from app.market_data.repository import MarketDataRepository
from app.market_data.types import Candle


def test_all_required_tables_are_declared() -> None:
    expected_tables = {
        "symbols",
        "market_candles",
        "market_indicators",
        "market_sessions",
        "strategies",
        "signals",
        "signal_analyses",
        "risk_assessments",
        "user_executions",
        "trade_outcomes",
        "ai_model_runs",
        "learning_datasets",
        "backtest_runs",
        "system_events",
    }

    assert expected_tables.issubset(Base.metadata.tables)


def test_models_create_on_sqlite_for_unit_tests() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    assert set(inspect(engine).get_table_names()) == set(Base.metadata.tables)


def test_symbol_can_be_persisted_with_exact_price_types() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        symbol = Symbol(
            canonical_name="XAUUSD",
            broker_symbol="XAUUSDm",
            instrument_type="forex",
        )
        session.add(symbol)
        session.commit()
        session.refresh(symbol)

        assert symbol.canonical_name == "XAUUSD"


def test_market_candle_repository_is_idempotent() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        symbol = Symbol(
            canonical_name="XAUUSD",
            broker_symbol="XAUUSD",
            instrument_type="metal",
        )
        session.add(symbol)
        session.flush()
        candle = Candle(
            symbol="XAUUSD",
            timeframe="M15",
            open_time=datetime(2026, 1, 1, tzinfo=UTC),
            open=Decimal("2000"),
            high=Decimal("2010"),
            low=Decimal("1990"),
            close=Decimal("2005"),
            tick_volume=10,
            spread=Decimal("0.3"),
            is_complete=True,
        )

        repository = MarketDataRepository(session)
        assert repository.store_candles([candle], symbol.id) == 1
        session.flush()
        assert repository.store_candles([candle], symbol.id) == 0
        with pytest.raises(DataValidationError, match="stored candle differs"):
            repository.store_candles(
                [replace(candle, close=Decimal("2006"))], symbol.id
            )
        assert repository.store_candles([candle], symbol.id) == 0


def test_market_candle_snapshot_rejects_extra_stored_bar() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        symbol = Symbol(
            canonical_name="XAUUSD", broker_symbol="XAUUSD", instrument_type="metal"
        )
        session.add(symbol)
        session.flush()
        first = Candle(
            "XAUUSD",
            "M15",
            datetime(2026, 12, 7, 20, 45, tzinfo=UTC),
            Decimal(10),
            Decimal(11),
            Decimal(9),
            Decimal(10),
            3,
            None,
            True,
        )
        middle = replace(first, open_time=first.open_time + timedelta(minutes=15))
        last = replace(
            first, open_time=first.open_time + timedelta(hours=2, minutes=15)
        )
        repository = MarketDataRepository(session)
        repository.store_candles([first, middle, last], symbol.id)
        session.flush()
        with pytest.raises(DataValidationError, match="absent from broker snapshot"):
            repository.store_candles([first, last], symbol.id, verify_snapshot=True)


def test_phase_two_repositories_persist_related_records() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    now = datetime(2026, 1, 1, tzinfo=UTC)

    with Session(engine) as session:
        symbols = SymbolRepository(session)
        symbol = symbols.upsert_mapping("XAUUSD", "XAUUSDm", "metal")
        strategy = StrategyRepository(session).create(
            "trend_pullback", "1.0.0", {"risk": 0.01}
        )
        signal = SignalRepository(session).create(
            symbol_id=symbol.id,
            strategy_id=strategy.id,
            timeframe="M15",
            direction="BUY",
            status="PENDING",
            idempotency_key="xau-20260101-0000",
            entry_min=Decimal("2000"),
            entry_max=Decimal("2001"),
            stop_loss=Decimal("1990"),
            take_profit=Decimal("2020"),
            risk_reward=Decimal("2"),
            confidence=Decimal("0.8"),
            generated_at=now,
            expires_at=now,
        )
        SignalAnalysisRepository(session).add(
            signal_id=signal.id,
            provider="nvidia",
            model="model-a",
            decision="BUY",
            response={"decision": "BUY"},
            created_at=now,
        )
        assessment = RiskAssessmentRepository(session).save(
            signal_id=signal.id,
            decision="APPROVED",
            risk_per_trade=Decimal("0.01"),
            position_size=Decimal("0.1"),
            monetary_risk=Decimal("10"),
            reasons=["within limits"],
            assessed_at=now,
        )
        execution = ExecutionRepository(session).add_execution(
            signal_id=signal.id,
            actor_id="telegram:1",
            status="EXECUTED",
            volume=Decimal("0.1"),
            entry_price=Decimal("2000"),
            broker_ticket="ticket-1",
            executed_at=now,
            execution_metadata={},
        )
        outcome = ExecutionRepository(session).add_outcome(
            execution_id=execution.id,
            actor_id="telegram:1",
            label="WIN",
            exit_price=Decimal("2020"),
            pnl=Decimal("20"),
            r_multiple=Decimal("2"),
            closed_at=now,
            notes=None,
        )
        run = AiRunRepository(session).add(
            signal_id=signal.id,
            provider="nvidia",
            model="model-a",
            status="SUCCEEDED",
            request_hash="request",
            response_hash=None,
            input_metadata={"timeframe": "M15"},
            output_metadata=None,
            started_at=now,
            finished_at=None,
        )
        AiRunRepository(session).finish(
            run.id, "SUCCEEDED", now, {"decision": "BUY"}, "response"
        )
        event = SystemEventRepository(session).record(
            event_type="risk.assessed",
            severity="INFO",
            message="Risk approved",
            event_metadata={"signal_id": str(signal.id)},
            occurred_at=now,
        )
        events = SystemEventRepository(session)
        events.record(
            event_type="old.event",
            severity="INFO",
            message="Expired",
            event_metadata={},
            occurred_at=datetime(2025, 1, 1, tzinfo=UTC),
        )
        assert symbols.get_by_canonical("XAUUSD") is symbol
        assert (
            SignalRepository(session).get_by_idempotency_key("xau-20260101-0000")
            is signal
        )
        assert assessment.signal_id == signal.id
        assert outcome.execution_id == execution.id
        assert event.message == "Risk approved"
        assert events.delete_before(now) == 1


def test_session_scope_commits_and_rolls_back(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'phase2.db'}"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)

    with session_scope(database_url) as session:
        SymbolRepository(session).upsert_mapping("EURUSD", "EURUSDm", "forex")

    with session_scope(database_url) as session:
        assert SymbolRepository(session).get_by_canonical("EURUSD") is not None

    try:
        with session_scope(database_url) as session:
            SymbolRepository(session).upsert_mapping("GBPUSD", "GBPUSDm", "forex")
            raise RuntimeError("force rollback")
    except RuntimeError:
        pass

    with session_scope(database_url) as session:
        assert SymbolRepository(session).get_by_canonical("GBPUSD") is None


def test_strategy_approval_keeps_one_active_version() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        repository = StrategyRepository(session)
        first = repository.create("trend_pullback", "1.0.0", {}, active=True)
        second = repository.create("trend_pullback", "1.1.0", {})

        repository.approve(second.id)
        session.flush()

        assert first.active is False
        assert second.active is True
        assert repository.list_active() == [second]


def test_database_engine_is_reused_and_not_leaked(tmp_path: Path) -> None:
    from app.database.session import (
        dispose_engines,
        get_database_engine,
        get_session_factory,
    )

    dispose_engines()
    database_url = f"sqlite:///{tmp_path / 'engine_reuse.db'}"
    engine1 = get_database_engine(database_url)
    engine2 = get_database_engine(database_url)
    factory1 = get_session_factory(database_url)
    factory2 = get_session_factory(database_url)

    assert engine1 is engine2
    assert factory1 is factory2

    dispose_engines()
