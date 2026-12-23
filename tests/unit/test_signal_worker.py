"""End-to-end SignalGenerationWorker tests (GAP-01)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.ai.consensus_engine import ConsensusEngine
from app.ai.consensus_persistence import ConsensusPersistenceService
from app.ai.orchestrator import AIOrchestrator
from app.analysis.market_structure import MarketStructure
from app.analysis.multi_timeframe import MultiTimeframeAnalysis
from app.database.models.base import Base
from app.database.models.entities import Strategy, Symbol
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


def _analysis(
    h1_trend: str = "BULLISH", m15_trend: str = "BULLISH"
) -> MultiTimeframeAnalysis:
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
        rr_basis="FINAL_TARGET",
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

    with (
        patch(
            "app.pipeline.signal_worker.analyze_multi_timeframe",
            return_value=_analysis(h1_trend="BULLISH", m15_trend="BEARISH"),
        ),
        patch(
            "app.pipeline.deterministic.analyze_multi_timeframe",
            return_value=_analysis(h1_trend="BULLISH", m15_trend="BEARISH"),
        ),
    ):
        with Session(engine) as session:
            result = worker.process(req, session)
            assert result.status == "NO_TRADE"
            assert result.signal is None
            assert result.notifications_sent == 0


@pytest.mark.parametrize("telegram_enabled", [True, False])
def test_worker_validates_signal_deterministic_only(telegram_enabled: bool) -> None:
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
        notification_service=notification_service if telegram_enabled else None,
        telegram_chat_ids=(42,) if telegram_enabled else (),
    )
    req = _request(sym_id, strat_id)

    with (
        patch(
            "app.pipeline.signal_worker.analyze_multi_timeframe",
            return_value=_analysis("BULLISH", "BULLISH"),
        ),
        patch(
            "app.pipeline.deterministic.analyze_multi_timeframe",
            return_value=_analysis("BULLISH", "BULLISH"),
        ),
        patch("app.pipeline.signal_worker.detect_m15_pullback", return_value=True),
        patch(
            "app.pipeline.signal_worker.detect_bullish_confirmation", return_value=True
        ),
        patch(
            "app.pipeline.signal_worker.detect_bearish_confirmation", return_value=False
        ),
    ):
        with Session(engine) as session:
            result = worker.process(req, session)
            session.commit()

            assert result.status == (
                "SIGNAL_DISPATCHED" if telegram_enabled else "SIGNAL_VALIDATED"
            )
            assert result.validation_mode == "DETERMINISTIC_ONLY"
            assert result.delivery_status == (
                "COMPLETE" if telegram_enabled else "DISABLED"
            )
            assert result.signal is not None
            assert result.signal.status == ("SENT" if telegram_enabled else "VALIDATED")
            assert result.notifications_sent == len(sender.messages)
            assert result.notifications_sent == int(telegram_enabled)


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

    with (
        patch(
            "app.pipeline.signal_worker.analyze_multi_timeframe",
            return_value=_analysis("BULLISH", "BULLISH"),
        ),
        patch(
            "app.pipeline.deterministic.analyze_multi_timeframe",
            return_value=_analysis("BULLISH", "BULLISH"),
        ),
        patch("app.pipeline.signal_worker.detect_m15_pullback", return_value=True),
        patch(
            "app.pipeline.signal_worker.detect_bullish_confirmation", return_value=True
        ),
        patch(
            "app.pipeline.signal_worker.detect_bearish_confirmation", return_value=False
        ),
    ):
        with Session(engine) as session:
            result = worker.process(req, session)
            session.commit()

            assert result.status == "AI_REJECTED"
            assert result.signal is not None
            assert result.signal.status == "REJECTED"
            assert result.notifications_sent == 0
            assert len(sender.messages) == 0


def test_worker_allows_single_model_when_configured_and_rejects_when_all_fail() -> None:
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
    single_model_persistence = ConsensusPersistenceService(
        ConsensusEngine(require_two_analyses=False, allow_single_model=True)
    )

    worker = SignalGenerationWorker(
        strategy_engine,
        RiskEngine(),
        ai_orchestrator=orchestrator,
        consensus_persistence=single_model_persistence,
        notification_service=notification_service,
        telegram_chat_ids=(42,),
    )
    req = _request(sym_id, strat_id)

    with (
        patch(
            "app.pipeline.signal_worker.analyze_multi_timeframe",
            return_value=_analysis("BULLISH", "BULLISH"),
        ),
        patch(
            "app.pipeline.deterministic.analyze_multi_timeframe",
            return_value=_analysis("BULLISH", "BULLISH"),
        ),
        patch("app.pipeline.signal_worker.detect_m15_pullback", return_value=True),
        patch(
            "app.pipeline.signal_worker.detect_bullish_confirmation", return_value=True
        ),
        patch(
            "app.pipeline.signal_worker.detect_bearish_confirmation", return_value=False
        ),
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

        all_fail_orch = AIOrchestrator(
            (
                FakeProvider("nvidia", model="m1", delay=0.05),
                FakeProvider("nvidia", model="m2", delay=0.05),
            ),
            timeout_seconds=0.001,
        )
        worker_fail = SignalGenerationWorker(
            strategy_engine,
            RiskEngine(),
            ai_orchestrator=all_fail_orch,
            consensus_persistence=single_model_persistence,
            notification_service=notification_service,
            telegram_chat_ids=(42,),
        )
        from dataclasses import replace

        req2 = replace(req, idempotency_key="worker-test-all-fail")
        with Session(engine) as session:
            result2 = worker_fail.process(req2, session)
            session.commit()

            assert result2.status == "AI_REJECTED"
            assert result2.signal is not None
            assert result2.signal.status == "REJECTED"


def test_worker_retries_only_the_chat_that_failed() -> None:
    engine, sym_id, strat_id = _setup_db()
    strategy_engine = StrategyEngine(
        StrategyRegistry({TrendPullbackStrategy.name: TrendPullbackStrategy()})
    )

    class FailingSender:
        failing = True

        def __init__(self) -> None:
            self.attempts: list[int] = []

        def send_message(
            self, chat_id: int, text: str, buttons: tuple[str, ...]
        ) -> int:
            self.attempts.append(chat_id)
            if chat_id == 43 and self.failing:
                raise RuntimeError("telegram unavailable")
            return chat_id + 100

    sender = FailingSender()
    notification_service = SignalNotificationService(
        sender,
        TelegramAuthorization({42, 43}),
        retries=0,
    )
    worker = SignalGenerationWorker(
        strategy_engine,
        RiskEngine(),
        notification_service=notification_service,
        telegram_chat_ids=(42, 43),
    )
    req = _request(sym_id, strat_id)

    with (
        patch(
            "app.pipeline.signal_worker.analyze_multi_timeframe",
            return_value=_analysis("BULLISH", "BULLISH"),
        ),
        patch(
            "app.pipeline.deterministic.analyze_multi_timeframe",
            return_value=_analysis("BULLISH", "BULLISH"),
        ),
        patch("app.pipeline.signal_worker.detect_m15_pullback", return_value=True),
        patch(
            "app.pipeline.signal_worker.detect_bullish_confirmation", return_value=True
        ),
        patch(
            "app.pipeline.signal_worker.detect_bearish_confirmation", return_value=False
        ),
    ):
        with Session(engine) as session:
            result = worker.process(req, session)
            session.commit()
            assert result.status == "TELEGRAM_FAILED"
            assert result.delivery_status == "PARTIAL"
            assert result.notifications_sent == 1
            assert result.signal is not None
            sender.failing = False
            worker.retry_failed_notifications(session, req.generated_at)
            worker.retry_failed_notifications(session, req.generated_at)
            assert result.signal.status == "SENT"
            assert sender.attempts == [42, 43, 43]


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

    with (
        patch(
            "app.pipeline.signal_worker.analyze_multi_timeframe",
            return_value=_analysis("BULLISH", "BULLISH"),
        ),
        patch(
            "app.pipeline.deterministic.analyze_multi_timeframe",
            return_value=_analysis("BULLISH", "BULLISH"),
        ),
        patch("app.pipeline.signal_worker.detect_m15_pullback", return_value=True),
        patch(
            "app.pipeline.signal_worker.detect_bullish_confirmation", return_value=True
        ),
        patch(
            "app.pipeline.signal_worker.detect_bearish_confirmation", return_value=False
        ),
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
