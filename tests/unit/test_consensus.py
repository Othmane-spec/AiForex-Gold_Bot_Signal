"""Consensus-engine tests."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.ai.consensus_engine import ConsensusEngine
from app.ai.consensus_persistence import ConsensusPersistenceService
from app.ai.orchestrator import AIOrchestrator
from app.database.models.base import Base
from app.database.models.entities import Signal, SignalAnalysis, SystemEvent
from app.database.repositories import StrategyRepository, SymbolRepository
from app.risk.types import RiskAssessment
from tests.unit.test_ai import FakeProvider, _context


def test_matching_buy_responses_produce_candidate() -> None:
    providers = (FakeProvider("anthropic"), FakeProvider("openai"))
    result = AIOrchestrator(providers).analyze(_context())

    consensus = ConsensusEngine().evaluate(result, "XAUUSD")

    assert consensus.decision == "CANDIDATE"
    assert consensus.direction == "BUY"


def test_provider_failure_produces_no_trade() -> None:
    slow = FakeProvider("anthropic", delay=0.05)
    result = AIOrchestrator((slow,), timeout_seconds=0.001).analyze(_context())

    consensus = ConsensusEngine().evaluate(result, "XAUUSD")

    assert consensus.decision == "NO_TRADE"
    assert consensus.direction is None


def test_mismatched_symbol_produces_no_trade() -> None:
    providers = (FakeProvider("anthropic"), FakeProvider("openai"))
    result = AIOrchestrator(providers).analyze(_context())

    consensus = ConsensusEngine().evaluate(result, "EURUSD")

    assert consensus.decision == "NO_TRADE"


def test_single_provider_is_not_consensus() -> None:
    result = AIOrchestrator((FakeProvider("anthropic"),)).analyze(_context())

    consensus = ConsensusEngine().evaluate(result, "XAUUSD")

    assert consensus.decision == "NO_TRADE"
    assert "two independent" in consensus.reason


def test_consensus_cannot_bypass_deterministic_direction_or_risk() -> None:
    result = AIOrchestrator(
        (FakeProvider("anthropic"), FakeProvider("openai"))
    ).analyze(_context())
    rejected = RiskAssessment(False, ("spread",), None, None, None)

    direction_result = ConsensusEngine().evaluate(
        result, "XAUUSD", deterministic_direction="SELL"
    )
    risk_result = ConsensusEngine().evaluate(
        result, "XAUUSD", deterministic_direction="BUY", risk_assessment=rejected
    )

    assert direction_result.decision == "NO_TRADE"
    assert "conflicts" in direction_result.reason
    assert risk_result.decision == "NO_TRADE"
    assert "risk gate" in risk_result.reason


def test_consensus_persistence_stores_sanitized_analyses_and_event() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    orchestration = AIOrchestrator(
        (FakeProvider("anthropic"), FakeProvider("openai"))
    ).analyze(_context())

    with Session(engine) as session:
        symbol = SymbolRepository(session).upsert_mapping("XAUUSD", "XAUUSDm", "metal")
        strategy = StrategyRepository(session).create("trend_pullback", "1.0.0", {})
        signal = Signal(
            symbol_id=symbol.id,
            strategy_id=strategy.id,
            timeframe="M15",
            direction="BUY",
            status="CANDIDATE",
            idempotency_key="consensus-test",
            entry_min=Decimal("2000"),
            entry_max=Decimal("2001"),
            stop_loss=Decimal("1990"),
            take_profit=Decimal("2020"),
            risk_reward=Decimal("2"),
            confidence=None,
            generated_at=now,
            expires_at=now + timedelta(minutes=15),
        )
        session.add(signal)
        session.flush()

        result = ConsensusPersistenceService().evaluate_and_persist(
            orchestration,
            session,
            signal_id=signal.id,
            expected_symbol="XAUUSD",
            deterministic_direction="BUY",
            occurred_at=now,
        )
        session.commit()

        assert result.consensus.decision == "CANDIDATE"
        assert result.persisted_analyses == 2
        assert len(session.scalars(select(SignalAnalysis)).all()) == 2
        event = session.scalar(select(SystemEvent))
        assert event is not None
        assert event.event_type == "ai.consensus.evaluated"
        assert "api_key" not in str(event.event_metadata).lower()


def test_dual_provider_technical_failure_returns_provider_failure() -> None:
    fast = FakeProvider("anthropic")
    slow = FakeProvider("openai", delay=0.05)
    result = AIOrchestrator((fast, slow), timeout_seconds=0.001).analyze(_context())

    consensus = ConsensusEngine().evaluate(result, "XAUUSD")

    assert consensus.decision == "PROVIDER_FAILURE"
    assert consensus.is_provider_failure is True
    assert consensus.direction is None


def test_neutral_no_trade_response_reports_direction_conflict_not_invalid_levels() -> (
    None
):
    from app.ai.schemas import AIResponseSchema

    class NeutralNoTradeProvider(FakeProvider):
        def analyze(self, prompt: str) -> AIResponseSchema:
            resp = super().analyze(prompt)
            return resp.model_copy(
                update={
                    "direction": "NEUTRAL",
                    "market_bias": "NEUTRAL",
                    "decision": "NO_TRADE",
                }
            )

    result = AIOrchestrator(
        (FakeProvider("anthropic"), NeutralNoTradeProvider("openai"))
    ).analyze(_context())

    consensus = ConsensusEngine().evaluate(result, "XAUUSD")

    assert consensus.decision == "NO_TRADE"
    assert consensus.is_provider_failure is False
    assert "conflict or are neutral" in consensus.reason


def test_consensus_single_model_policy_and_error_persistence() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    orchestration = AIOrchestrator(
        (FakeProvider("anthropic"), FakeProvider("openai", delay=0.05)),
        timeout_seconds=0.001,
    ).analyze(_context())

    # Strict dual-AI rejects
    strict = ConsensusEngine(
        require_two_analyses=True, allow_single_model=False
    ).evaluate(orchestration, "XAUUSD")
    assert strict.decision == "PROVIDER_FAILURE"

    # Explicit single-model degradation accepts the 1 valid response
    with Session(engine) as session:
        symbol = SymbolRepository(session).upsert_mapping("XAUUSD", "XAUUSDm", "metal")
        strategy = StrategyRepository(session).create("trend_pullback", "1.0.0", {})
        signal = Signal(
            symbol_id=symbol.id,
            strategy_id=strategy.id,
            timeframe="M15",
            direction="BUY",
            status="CANDIDATE",
            idempotency_key="consensus-single-model",
            entry_min=Decimal("2000"),
            entry_max=Decimal("2001"),
            stop_loss=Decimal("1990"),
            take_profit=Decimal("2020"),
            risk_reward=Decimal("2"),
            confidence=None,
            generated_at=now,
            expires_at=now + timedelta(minutes=15),
        )
        session.add(signal)
        session.flush()

        persisted = ConsensusPersistenceService(
            ConsensusEngine(require_two_analyses=False, allow_single_model=True)
        ).evaluate_and_persist(
            orchestration,
            session,
            signal_id=signal.id,
            expected_symbol="XAUUSD",
            deterministic_direction="BUY",
            occurred_at=now,
        )
        session.commit()

        assert persisted.consensus.decision == "CANDIDATE"
        # Both valid and ERROR provider rows are persisted for full auditability
        assert persisted.persisted_analyses == 2
        rows = session.scalars(select(SignalAnalysis)).all()
        assert {r.decision for r in rows} == {"VALIDATE", "ERROR"}
