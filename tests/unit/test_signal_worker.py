"""End-to-end SignalGenerationWorker tests (GAP-01)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pandas as pd
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.ai.consensus_engine import ConsensusEngine
from app.ai.consensus_persistence import ConsensusPersistenceService
from app.ai.orchestrator import AIOrchestrator
from app.analysis.market_structure import MarketStructure
from app.analysis.multi_timeframe import MultiTimeframeAnalysis
from app.database.models.base import Base
from app.database.models.entities import Signal, Strategy, Symbol
from app.market_data.types import SymbolSpecification
from app.pipeline.signal_worker import (
    SignalGenerationWorker,
    WorkerEvaluationRequest,
)
from app.risk.risk_engine import RiskEngine
from app.strategies.strategy_engine import StrategyEngine
from app.strategies.strategy_registry import StrategyRegistry
from app.strategies.trend_pullback import TrendPullbackStrategy
from app.telegram.authorization import TelegramAuthorization
from app.telegram.notifications import SignalNotificationService
from tests.unit.test_ai import FakeProvider
from tests.unit.test_telegram import FakeSender


def _structure(trend: str) -> MarketStructure:
    return MarketStructure(
        trend=trend,
        swing_high=2020.0,
        swing_low=1980.0,
        bos=None,
        choch=None,
        support=1980.0,
        resistance=2020.0,
        liquidity_sweep=None,
    )


def _analysis(h1_trend: str = "BULLISH", m15_trend: str = "BULLISH") -> MultiTimeframeAnalysis:
    indicators = pd.DataFrame(
        {
            "atr_14": [Decimal("10")],
            "ema_50": [2000.0],
            "rsi_14": [50.0],
            "macd_histogram": [0.5],
        }
    )
    return MultiTimeframeAnalysis(
        h1=_structure(h1_trend),
        m15=_structure(m15_trend),
        h1_indicators=indicators,
        m15_indicators=indicators,
    )


def _request(symbol_id, strategy_id) -> WorkerEvaluationRequest:
    index = pd.date_range("2026-01-01", periods=220, freq="15min", tz="UTC")
    frame = pd.DataFrame(
        {
            "open": 2000.0,
            "high": 2010.0,
            "low": 1990.0,
            "close": 2000.0,
            "is_complete": True,
        },
        index=index,
    )
    return WorkerEvaluationRequest(
        symbol="XAUUSD",
        symbol_id=symbol_id,
        strategy_id=strategy_id,
        strategy_name="trend_pullback",
        h1=frame,
        m15=frame,
        bid=Decimal("2000"),
        ask=Decimal("2001"),
        max_spread=Decimal("3"),
        min_risk_reward=Decimal("2"),
        news_status="CLEAR",
        account_equity=Decimal("10000"),
        risk_per_trade=Decimal("0.005"),
        max_risk_per_trade=Decimal("0.01"),
        simultaneous_trades=0,
        max_simultaneous_trades=2,
        daily_drawdown=Decimal("0.01"),
        max_daily_drawdown=Decimal("0.02"),
        symbol_specification=SymbolSpecification(
            symbol="XAUUSDm",
            point=Decimal("0.01"),
            tick_size=Decimal("0.1"),
            tick_value=Decimal("1"),
            contract_size=Decimal("100"),
            volume_min=Decimal("0.01"),
            volume_max=Decimal("100"),
            volume_step=Decimal("0.01"),
            currency_profit="USD",
        ),
        prices_are_stale=False,
        idempotency_key="worker-test-1",
        generated_at=datetime(2026, 1, 1, tzinfo=UTC),
        expires_at=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=15),
    )


def _setup_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        sym = Symbol(
            canonical_name="XAUUSD",
            broker_symbol="XAUUSDm",
            instrument_type="metal",
            active=True,
        )
        strat = Strategy(
            name="trend_pullback",
            version="1.0.0",
            configuration={},
            active=True,
        )
        session.add_all([sym, strat])
        session.commit()
        sym_id, strat_id = sym.id, strat.id
    return engine, sym_id, strat_id


def test_worker_returns_no_trade_when_trends_conflict() -> None:
    engine, sym_id, strat_id = _setup_db()
    strategy_engine = StrategyEngine(
        StrategyRegistry({TrendPullbackStrategy.name: TrendPullbackStrategy()})
    )
    worker = SignalGenerationWorker(strategy_engine, RiskEngine())
    req = _request(sym_id, strat_id)

    with patch(
        "app.pipeline.signal_worker.analyze_multi_timeframe",
        return_value=_analysis(h1_trend="BULLISH", m15_trend="BEARISH"),
    ), patch(
        "app.pipeline.deterministic.analyze_multi_timeframe",
        return_value=_analysis(h1_trend="BULLISH", m15_trend="BEARISH"),
    ):
        with Session(engine) as session:
            result = worker.process(req, session)
            assert result.status == "NO_TRADE"
            assert result.signal is None
            assert result.notifications_sent == 0


def test_worker_dispatches_signal_deterministic_only() -> None:
    engine, sym_id, strat_id = _setup_db()
    strategy_engine = StrategyEngine(
        StrategyRegistry({TrendPullbackStrategy.name: TrendPullbackStrategy()})
    )
    sender = FakeSender()
    auth = TelegramAuthorization({42})
    notification_service = SignalNotificationService(sender, auth)

    worker = SignalGenerationWorker(
        strategy_engine,
        RiskEngine(),
        notification_service=notification_service,
        telegram_chat_ids=(42,),
    )
    req = _request(sym_id, strat_id)

    with patch(
        "app.pipeline.signal_worker.analyze_multi_timeframe",
        return_value=_analysis("BULLISH", "BULLISH"),
    ), patch(
        "app.pipeline.deterministic.analyze_multi_timeframe",
        return_value=_analysis("BULLISH", "BULLISH"),
    ), patch(
        "app.pipeline.signal_worker.detect_m15_pullback", return_value=True
    ), patch(
        "app.pipeline.signal_worker.detect_bullish_confirmation", return_value=True
    ), patch(
        "app.pipeline.signal_worker.detect_bearish_confirmation", return_value=False
    ):
        with Session(engine) as session:
            result = worker.process(req, session)
            session.commit()

            assert result.status == "SIGNAL_DISPATCHED"
            assert result.signal is not None
            assert result.signal.status == "SENT"
            assert result.notifications_sent == 1
            assert len(sender.messages) == 1


def test_worker_rejects_when_ai_consensus_disagrees() -> None:
    engine, sym_id, strat_id = _setup_db()
    strategy_engine = StrategyEngine(
        StrategyRegistry({TrendPullbackStrategy.name: TrendPullbackStrategy()})
    )
    sender = FakeSender()
    auth = TelegramAuthorization({42})
    notification_service = SignalNotificationService(sender, auth)

    # Provider returning SELL when deterministic is BUY -> consensus mismatch
    from app.ai.schemas import AIResponseSchema

    class SellProvider(FakeProvider):
        def analyze(self, prompt: str) -> AIResponseSchema:
            resp = super().analyze(prompt)
            return resp.model_copy(update={"direction": "SELL", "decision": "NO_TRADE"})

    analyst_a = FakeProvider("nvidia", model="mistral-large")
    analyst_b = SellProvider("nvidia", model="nemotron-3.5")
    orchestrator = AIOrchestrator((analyst_a, analyst_b))

    worker = SignalGenerationWorker(
        strategy_engine,
        RiskEngine(),
        ai_orchestrator=orchestrator,
        notification_service=notification_service,
        telegram_chat_ids=(42,),
    )
    req = _request(sym_id, strat_id)

    with patch(
        "app.pipeline.signal_worker.analyze_multi_timeframe",
        return_value=_analysis("BULLISH", "BULLISH"),
    ), patch(
        "app.pipeline.deterministic.analyze_multi_timeframe",
        return_value=_analysis("BULLISH", "BULLISH"),
    ), patch(
        "app.pipeline.signal_worker.detect_m15_pullback", return_value=True
    ), patch(
        "app.pipeline.signal_worker.detect_bullish_confirmation", return_value=True
    ), patch(
        "app.pipeline.signal_worker.detect_bearish_confirmation", return_value=False
    ):
        with Session(engine) as session:
            result = worker.process(req, session)
            session.commit()

            assert result.status == "AI_REJECTED"
            assert result.signal is not None
            assert result.signal.status == "REJECTED"
            assert result.notifications_sent == 0
            assert len(sender.messages) == 0


def test_worker_falls_back_to_deterministic_on_provider_failure_and_sends_setup_context() -> None:
    engine, sym_id, strat_id = _setup_db()
    strategy_engine = StrategyEngine(
        StrategyRegistry({TrendPullbackStrategy.name: TrendPullbackStrategy()})
    )
    sender = FakeSender()
    auth = TelegramAuthorization({42})
    notification_service = SignalNotificationService(sender, auth)

    analyst_a = FakeProvider("nvidia", model="nemotron-nano")
    analyst_b = FakeProvider("nvidia", model="nemotron-super", delay=0.05)
    orchestrator = AIOrchestrator((analyst_a, analyst_b), timeout_seconds=0.001)

    worker = SignalGenerationWorker(
        strategy_engine,
        RiskEngine(),
        ai_orchestrator=orchestrator,
        notification_service=notification_service,
        telegram_chat_ids=(42,),
    )
    req = _request(sym_id, strat_id)

    with patch(
        "app.pipeline.signal_worker.analyze_multi_timeframe",
        return_value=_analysis("BULLISH", "BULLISH"),
    ), patch(
        "app.pipeline.deterministic.analyze_multi_timeframe",
        return_value=_analysis("BULLISH", "BULLISH"),
    ), patch(
        "app.pipeline.signal_worker.detect_m15_pullback", return_value=True
    ), patch(
        "app.pipeline.signal_worker.detect_bullish_confirmation", return_value=True
    ), patch(
        "app.pipeline.signal_worker.detect_bearish_confirmation", return_value=False
    ):
        with Session(engine) as session:
            result = worker.process(req, session)
            session.commit()

            assert result.status == "SIGNAL_DISPATCHED"
            assert result.signal is not None
            assert result.signal.status == "SENT"
            assert result.consensus is not None
            assert result.consensus.decision == "PROVIDER_FAILURE"
            assert result.notifications_sent == 1
            assert len(sender.messages) == 1
            assert len(analyst_a.prompts) == 1
            assert "deterministic_setup" in analyst_a.prompts[0]
            assert "trend_pullback" in analyst_a.prompts[0]


def test_worker_reports_telegram_delivery_failure() -> None:
    engine, sym_id, strat_id = _setup_db()
    strategy_engine = StrategyEngine(
        StrategyRegistry({TrendPullbackStrategy.name: TrendPullbackStrategy()})
    )

    class FailingSender:
        def send_message(self, chat_id: int, text: str, buttons: tuple[str, ...]) -> None:
            raise RuntimeError("telegram unavailable")

    notification_service = SignalNotificationService(
        FailingSender(),
        TelegramAuthorization({42}),
        retries=0,
    )
    worker = SignalGenerationWorker(
        strategy_engine,
        RiskEngine(),
        notification_service=notification_service,
        telegram_chat_ids=(42,),
    )
    req = _request(sym_id, strat_id)

    with patch(
        "app.pipeline.signal_worker.analyze_multi_timeframe",
        return_value=_analysis("BULLISH", "BULLISH"),
    ), patch(
        "app.pipeline.deterministic.analyze_multi_timeframe",
        return_value=_analysis("BULLISH", "BULLISH"),
    ), patch(
        "app.pipeline.signal_worker.detect_m15_pullback", return_value=True
    ), patch(
        "app.pipeline.signal_worker.detect_bullish_confirmation", return_value=True
    ), patch(
        "app.pipeline.signal_worker.detect_bearish_confirmation", return_value=False
    ):
        with Session(engine) as session:
            result = worker.process(req, session)

    assert result.status == "TELEGRAM_FAILED"
    assert result.notifications_sent == 0


def test_worker_with_dual_ai_consensus() -> None:
    engine, sym_id, strat_id = _setup_db()
    strategy_engine = StrategyEngine(
        StrategyRegistry({TrendPullbackStrategy.name: TrendPullbackStrategy()})
    )
    sender = FakeSender()
    auth = TelegramAuthorization({42})
    notification_service = SignalNotificationService(sender, auth)

    analyst_a = FakeProvider("nvidia", model="mistral-large")
    analyst_b = FakeProvider("nvidia", model="nemotron-3.5")
    orchestrator = AIOrchestrator((analyst_a, analyst_b))

    worker = SignalGenerationWorker(
        strategy_engine,
        RiskEngine(),
        ai_orchestrator=orchestrator,
        notification_service=notification_service,
        telegram_chat_ids=(42,),
    )
    req = _request(sym_id, strat_id)

    with patch(
        "app.pipeline.signal_worker.analyze_multi_timeframe",
        return_value=_analysis("BULLISH", "BULLISH"),
    ), patch(
        "app.pipeline.deterministic.analyze_multi_timeframe",
        return_value=_analysis("BULLISH", "BULLISH"),
    ), patch(
        "app.pipeline.signal_worker.detect_m15_pullback", return_value=True
    ), patch(
        "app.pipeline.signal_worker.detect_bullish_confirmation", return_value=True
    ), patch(
        "app.pipeline.signal_worker.detect_bearish_confirmation", return_value=False
    ):
        with Session(engine) as session:
            result = worker.process(req, session)
            session.commit()

            assert result.status == "SIGNAL_DISPATCHED"
            assert result.signal is not None
            assert result.signal.status == "SENT"
            assert result.consensus is not None
            assert result.consensus.decision == "CANDIDATE"
            assert result.notifications_sent == 1
            assert len(sender.messages) == 1


def test_worker_rejects_when_ai_consensus_disagrees() -> None:
    engine, sym_id, strat_id = _setup_db()
    strategy_engine = StrategyEngine(
        StrategyRegistry({TrendPullbackStrategy.name: TrendPullbackStrategy()})
    )
    sender = FakeSender()
    auth = TelegramAuthorization({42})
    notification_service = SignalNotificationService(sender, auth)

    # Provider returning SELL when deterministic is BUY -> consensus mismatch
    from app.ai.schemas import AIResponseSchema

    class SellProvider(FakeProvider):
        def analyze(self, prompt: str) -> AIResponseSchema:
            resp = super().analyze(prompt)
            return resp.model_copy(update={"direction": "SELL", "decision": "NO_TRADE"})

    analyst_a = FakeProvider("nvidia", model="mistral-large")
    analyst_b = SellProvider("nvidia", model="nemotron-3.5")
    orchestrator = AIOrchestrator((analyst_a, analyst_b))

    worker = SignalGenerationWorker(
        strategy_engine,
        RiskEngine(),
        ai_orchestrator=orchestrator,
        notification_service=notification_service,
        telegram_chat_ids=(42,),
    )
    req = _request(sym_id, strat_id)

    with patch(
        "app.pipeline.signal_worker.analyze_multi_timeframe",
        return_value=_analysis("BULLISH", "BULLISH"),
    ), patch(
        "app.pipeline.deterministic.analyze_multi_timeframe",
        return_value=_analysis("BULLISH", "BULLISH"),
    ), patch(
        "app.pipeline.signal_worker.detect_m15_pullback", return_value=True
    ), patch(
        "app.pipeline.signal_worker.detect_bullish_confirmation", return_value=True
    ), patch(
        "app.pipeline.signal_worker.detect_bearish_confirmation", return_value=False
    ):
        with Session(engine) as session:
            result = worker.process(req, session)
            session.commit()

            assert result.status == "AI_REJECTED"
            assert result.signal is not None
            assert result.signal.status == "REJECTED"
            assert result.notifications_sent == 0
            assert len(sender.messages) == 0


def test_worker_falls_back_to_deterministic_on_provider_failure_and_sends_setup_context() -> None:
    engine, sym_id, strat_id = _setup_db()
    strategy_engine = StrategyEngine(
        StrategyRegistry({TrendPullbackStrategy.name: TrendPullbackStrategy()})
    )
    sender = FakeSender()
    auth = TelegramAuthorization({42})
    notification_service = SignalNotificationService(sender, auth)

    analyst_a = FakeProvider("nvidia", model="nemotron-nano")
    analyst_b = FakeProvider("nvidia", model="nemotron-super", delay=0.05)
    orchestrator = AIOrchestrator((analyst_a, analyst_b), timeout_seconds=0.001)

    worker = SignalGenerationWorker(
        strategy_engine,
        RiskEngine(),
        ai_orchestrator=orchestrator,
        notification_service=notification_service,
        telegram_chat_ids=(42,),
    )
    req = _request(sym_id, strat_id)

    with patch(
        "app.pipeline.signal_worker.analyze_multi_timeframe",
        return_value=_analysis("BULLISH", "BULLISH"),
    ), patch(
        "app.pipeline.deterministic.analyze_multi_timeframe",
        return_value=_analysis("BULLISH", "BULLISH"),
    ), patch(
        "app.pipeline.signal_worker.detect_m15_pullback", return_value=True
    ), patch(
        "app.pipeline.signal_worker.detect_bullish_confirmation", return_value=True
    ), patch(
        "app.pipeline.signal_worker.detect_bearish_confirmation", return_value=False
    ):
        with Session(engine) as session:
            result = worker.process(req, session)
            session.commit()

            assert result.status == "SIGNAL_DISPATCHED"
            assert result.signal is not None
            assert result.signal.status == "SENT"
            assert result.consensus is not None
            assert result.consensus.decision == "PROVIDER_FAILURE"
            assert result.notifications_sent == 1
            assert len(sender.messages) == 1
            assert len(analyst_a.prompts) == 1
            assert "deterministic_setup" in analyst_a.prompts[0]
            assert "trend_pullback" in analyst_a.prompts[0]
