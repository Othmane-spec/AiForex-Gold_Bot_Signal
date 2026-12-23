"""Phase 7 paper-trading end-to-end validation suite."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from uuid import uuid4

import pandas as pd
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.ai.orchestrator import AIOrchestrator
from app.ai.schemas import AIResponseSchema
from app.analysis.market_structure import MarketStructure
from app.analysis.multi_timeframe import MultiTimeframeAnalysis
from app.api.dashboard import (
    _dashboard_cache,
    get_notification_history,
    get_performance,
    list_performance_trades,
    list_signals,
)
from app.database.models.base import Base
from app.database.models.entities import (
    MarketCandle,
    NotificationDelivery,
    PerformanceTrade,
    Signal,
    Strategy,
    Symbol,
    TradeExit,
)
from app.market_data.runner import MarketDataProcess
from app.market_data.types import (
    AccountSnapshot,
    Candle,
    SymbolSpecification,
    Tick,
)
from app.performance.simulation import evaluate_expired_signals
from app.pipeline.signal_worker import (
    SignalGenerationWorker,
    WorkerEvaluationRequest,
)
from app.risk.risk_engine import RiskEngine
from app.strategies.strategy_engine import StrategyEngine
from app.strategies.strategy_registry import StrategyRegistry
from app.strategies.trend_pullback import TrendPullbackStrategy
from app.telegram.authorization import TelegramAuthorization
from app.telegram.delivery import NotificationDeliveryManager
from app.telegram.lifecycle_notifier import TradeLifecycleNotifier
from app.telegram.notifications import SignalNotificationService


class RecordingTelegramSender:
    """In-memory Telegram sender recording message IDs and reply chains."""

    def __init__(self) -> None:
        self.next_id = 5000
        self.sent: list[tuple[int, str, int | None]] = []

    def send_message(
        self,
        chat_id: int,
        text: str,
        buttons: tuple[str, ...] = (),
        *,
        reply_to_message_id: int | None = None,
    ) -> int:
        _ = buttons
        self.next_id += 1
        self.sent.append((chat_id, text, reply_to_message_id))
        return self.next_id


class PaperAIProvider:
    """Configurable AI provider for paper-trading consensus & failure tests."""

    def __init__(
        self,
        name: str,
        model: str,
        *,
        decision: str = "VALIDATE",
        direction: str = "BUY",
        fail: bool = False,
    ) -> None:
        self.name = name
        self.model = model
        self._decision = decision
        self._direction = direction
        self._fail = fail

    def analyze(self, prompt: str) -> AIResponseSchema:
        _ = prompt
        if self._fail:
            raise TimeoutError(f"provider {self.model} timed out")
        return AIResponseSchema(
            symbol="XAUUSD",
            timeframe="M15",
            direction=self._direction,  # type: ignore[arg-type]
            market_bias="BULLISH" if self._direction == "BUY" else "BEARISH",
            trend_confirmation=True,
            structure_confirmation=True,
            entry_zone={"min": "2000", "max": "2001"},
            stop_loss=Decimal("1990.00"),
            take_profit=Decimal("2020.00"),
            confidence=Decimal("0.88"),
            reasoning=["Confirmed H1 bullish alignment and M15 pullback."],
            invalidation_conditions=["H1 structure breaks"],
            decision=self._decision,  # type: ignore[arg-type]
        )


def _setup_paper_db() -> tuple:
    engine = create_engine("sqlite+pysqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        sym = Symbol(
            canonical_name="XAUUSD",
            broker_symbol="XAUUSD",
            instrument_type="METAL",
            active=True,
        )
        strat = Strategy(
            name=TrendPullbackStrategy.name,
            version="1.0.0",
            configuration={},
            active=True,
        )
        session.add_all([sym, strat])
        session.commit()
        return engine, sym.id, strat.id


def _candle_df(base_price: float = 2000.0, count: int = 220) -> pd.DataFrame:
    start = datetime(2026, 11, 25, 0, 0, tzinfo=UTC)
    rows = []
    for i in range(count):
        p = base_price + i * 0.05
        rows.append(
            {
                "open": p,
                "high": p + 10.0,
                "low": p - 10.0,
                "close": p + 0.5,
                "is_complete": True,
                "tick_volume": 150,
            }
        )
    idx = [start + timedelta(minutes=15 * i) for i in range(count)]
    return pd.DataFrame(rows, index=pd.DatetimeIndex(idx))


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


def _mock_mtf() -> MultiTimeframeAnalysis:
    indicators = pd.DataFrame(
        {
            "atr_14": [Decimal("10")],
            "ema_50": [2000.0],
            "rsi_14": [50.0],
            "macd_histogram": [0.5],
        }
    )
    return MultiTimeframeAnalysis(
        h1=_structure("BULLISH"),
        m15=_structure("BULLISH"),
        h1_indicators=indicators,
        m15_indicators=indicators,
    )


def _spec(symbol: str = "XAUUSD") -> SymbolSpecification:
    return SymbolSpecification(
        symbol=symbol,
        point=Decimal("0.01"),
        tick_size=Decimal("0.1"),
        tick_value=Decimal("1"),
        contract_size=Decimal("100"),
        volume_min=Decimal("0.01"),
        volume_max=Decimal("100"),
        volume_step=Decimal("0.01"),
        currency_profit="USD",
    )


def _worker_request(
    sym_id: object,
    strat_id: object,
    *,
    now: datetime,
    stale: bool = False,
    idempotency_key: str | None = None,
) -> WorkerEvaluationRequest:
    h1 = _candle_df(1990.0)
    m15 = _candle_df(2000.0)
    return WorkerEvaluationRequest(
        symbol="XAUUSD",
        symbol_id=sym_id,  # type: ignore[arg-type]
        strategy_id=strat_id,  # type: ignore[arg-type]
        strategy_name=TrendPullbackStrategy.name,
        h1=h1,
        m15=m15,
        bid=Decimal("2000.00"),
        ask=Decimal("2001.00"),
        max_spread=Decimal("3.00"),
        min_risk_reward=Decimal("2.0"),
        rr_basis="FINAL_TARGET",  # legacy offline lifecycle regression, not live policy
        news_status="CLEAR",
        account_equity=Decimal("10000.00"),
        risk_per_trade=Decimal("0.005"),
        max_risk_per_trade=Decimal("0.01"),
        simultaneous_trades=0,
        max_simultaneous_trades=2,
        daily_drawdown=Decimal("0.01"),
        max_daily_drawdown=Decimal("0.02"),
        symbol_specification=_spec(),
        prices_are_stale=stale,
        idempotency_key=idempotency_key or f"paper-{uuid4()}",
        generated_at=now,
        expires_at=now + timedelta(hours=4),
    )


def test_paper_trading_complete_signal_lifecycle() -> None:
    engine, sym_id, strat_id = _setup_paper_db()
    t0 = datetime(2026, 11, 26, 10, 0, tzinfo=UTC)
    sender = RecordingTelegramSender()
    auth = TelegramAuthorization({42})
    notif_service = SignalNotificationService(sender, auth, retries=0)
    delivery_mgr = NotificationDeliveryManager(sender, auth, sleeper=lambda _: None)
    lifecycle_notifier = TradeLifecycleNotifier(delivery_mgr, (42,))

    worker = SignalGenerationWorker(
        StrategyEngine(
            StrategyRegistry({TrendPullbackStrategy.name: TrendPullbackStrategy()})
        ),
        RiskEngine(),
        ai_orchestrator=AIOrchestrator(
            (
                PaperAIProvider("nvidia", "model-a"),
                PaperAIProvider("nvidia", "model-b"),
            )
        ),
        notification_service=notif_service,
        telegram_chat_ids=(42,),
    )

    with (
        patch(
            "app.pipeline.signal_worker.analyze_multi_timeframe",
            return_value=_mock_mtf(),
        ),
        patch(
            "app.pipeline.deterministic.analyze_multi_timeframe",
            return_value=_mock_mtf(),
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
            res = worker.process(_worker_request(sym_id, strat_id, now=t0), session)
            assert res.status == "SIGNAL_DISPATCHED"
            assert res.signal is not None
            assert res.signal.status == "SENT"
            sig = res.signal

            # Feed complete M15 candles: price-touch entry, actual TP1 and final TP.
            sig_entry = sig.entry_max
            sig_risk = sig_entry - sig.stop_loss
            tp1_price = sig.take_profit_1 or (sig_entry + sig_risk)
            final_price = sig.take_profit
            spread = Decimal(
                sig.performance_metadata["simulation_plan"]["spread_price"]
            )
            bid_entry = sig_entry - spread

            session.add_all(
                [
                    MarketCandle(
                        symbol_id=sym_id,
                        timeframe="M15",
                        open_time=t0,
                        open=bid_entry,
                        high=bid_entry + Decimal("0.10"),
                        low=bid_entry - Decimal("0.10"),
                        close=bid_entry,
                        tick_volume=100,
                        is_complete=True,
                    ),
                    MarketCandle(
                        symbol_id=sym_id,
                        timeframe="M15",
                        open_time=t0 + timedelta(minutes=15),
                        open=sig_entry + Decimal("0.20"),
                        high=tp1_price + Decimal("0.20"),
                        low=sig_entry + Decimal("0.10"),
                        close=tp1_price,
                        tick_volume=120,
                        is_complete=True,
                    ),
                    MarketCandle(
                        symbol_id=sym_id,
                        timeframe="M15",
                        open_time=t0 + timedelta(minutes=30),
                        open=tp1_price,
                        high=final_price + Decimal("0.50"),
                        low=tp1_price,
                        close=final_price,
                        tick_volume=140,
                        is_complete=True,
                    ),
                ]
            )
            session.commit()

            evaluate_expired_signals(session, now=t0 + timedelta(minutes=45))
            sent_lifecycle = lifecycle_notifier.process_pending(
                session, now=t0 + timedelta(minutes=46)
            )
            session.commit()

            assert sent_lifecycle >= 2
            # All lifecycle replies point to the original NEW_SIGNAL message_id (5001)
            assert all(reply_id == 5001 for _, _, reply_id in sender.sent[1:])

            trade = session.scalar(
                select(PerformanceTrade).where(PerformanceTrade.signal_id == sig.id)
            )
            assert trade is not None
            assert trade.status == "CLOSED"
            assert trade.outcome == "WIN"

            exits = session.scalars(
                select(TradeExit).where(TradeExit.performance_trade_id == trade.id)
            ).all()
            assert len(exits) >= 1


def test_paper_trading_mt5_and_ai_failures_fail_closed() -> None:
    engine, sym_id, strat_id = _setup_paper_db()
    t0 = datetime(2026, 11, 26, 10, 0, tzinfo=UTC)
    sender = RecordingTelegramSender()
    auth = TelegramAuthorization({42})
    notif_service = SignalNotificationService(sender, auth, retries=0)

    # 1. MT5 gateway failure in MarketDataRunner.evaluate_signals -> graceful skip
    class FailingGateway:
        def fetch_candles(self, *args, **kwargs) -> list[Candle]:
            return []

        def get_tick(self, symbol: str) -> Tick:
            raise ConnectionError("MT5 terminal disconnected")

        def get_symbol_specification(self, symbol: str) -> SymbolSpecification:
            raise ConnectionError("MT5 terminal disconnected")

        def get_account_snapshot(self) -> AccountSnapshot:
            raise ConnectionError("MT5 terminal disconnected")

    with Session(engine) as session:
        for i in range(210):
            session.add(
                MarketCandle(
                    symbol_id=sym_id,
                    timeframe="M15",
                    open_time=t0 - timedelta(minutes=15 * (210 - i)),
                    open=Decimal("2000"),
                    high=Decimal("2001"),
                    low=Decimal("1999"),
                    close=Decimal("2000.5"),
                    tick_volume=100,
                    is_complete=True,
                )
            )
            session.add(
                MarketCandle(
                    symbol_id=sym_id,
                    timeframe="H1",
                    open_time=t0 - timedelta(hours=210 - i),
                    open=Decimal("2000"),
                    high=Decimal("2002"),
                    low=Decimal("1998"),
                    close=Decimal("2001"),
                    tick_volume=100,
                    is_complete=True,
                )
            )
        session.commit()

    runner = MarketDataProcess(
        FailingGateway(),  # type: ignore[arg-type]
        {"XAUUSD": "XAUUSD"},
        database_url="sqlite+pysqlite:///:memory:",
    )
    with patch(
        "app.market_data.runner.session_scope",
        side_effect=lambda *a, **kw: Session(engine),
    ):
        assert runner.evaluate_signals(now=t0) == []

    # 2. Stale tick -> RISK_REJECTED, 0 Telegram notifications
    worker_stale = SignalGenerationWorker(
        StrategyEngine(
            StrategyRegistry({TrendPullbackStrategy.name: TrendPullbackStrategy()})
        ),
        RiskEngine(),
        ai_orchestrator=AIOrchestrator(
            (PaperAIProvider("nvidia", "a"), PaperAIProvider("nvidia", "b"))
        ),
        notification_service=notif_service,
        telegram_chat_ids=(42,),
    )
    with (
        patch(
            "app.pipeline.signal_worker.analyze_multi_timeframe",
            return_value=_mock_mtf(),
        ),
        patch(
            "app.pipeline.deterministic.analyze_multi_timeframe",
            return_value=_mock_mtf(),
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
            res_stale = worker_stale.process(
                _worker_request(sym_id, strat_id, now=t0, stale=True), session
            )
            assert res_stale.status == "RISK_REJECTED"
            assert len(sender.sent) == 0

            # 3. One AI provider fails -> fail-closed AI_REJECTED, Signal REJECTED
            worker_ai_fail = SignalGenerationWorker(
                StrategyEngine(
                    StrategyRegistry(
                        {TrendPullbackStrategy.name: TrendPullbackStrategy()}
                    )
                ),
                RiskEngine(),
                ai_orchestrator=AIOrchestrator(
                    (
                        PaperAIProvider("nvidia", "a"),
                        PaperAIProvider("nvidia", "b", fail=True),
                    )
                ),
                notification_service=notif_service,
                telegram_chat_ids=(42,),
            )
            res_ai = worker_ai_fail.process(
                _worker_request(sym_id, strat_id, now=t0), session
            )
            session.commit()
            assert res_ai.status == "AI_REJECTED"
            assert res_ai.signal is not None
            assert res_ai.signal.status == "REJECTED"
            assert len(sender.sent) == 0


def test_paper_trading_duplicate_prevention_for_sent_signal() -> None:
    engine, sym_id, strat_id = _setup_paper_db()
    t0 = datetime(2026, 11, 26, 10, 0, tzinfo=UTC)

    with Session(engine) as session:
        # Active SENT signal within SL/TP and expiry bounds
        session.add(
            Signal(
                symbol_id=sym_id,
                strategy_id=strat_id,
                timeframe="M15",
                direction="BUY",
                status="SENT",
                idempotency_key="active-sent-1",
                entry_min=Decimal("2000.00"),
                entry_max=Decimal("2001.00"),
                stop_loss=Decimal("1990.00"),
                take_profit=Decimal("2025.00"),
                risk_reward=Decimal("2.40"),
                confidence=Decimal("0.85"),
                generated_at=t0 - timedelta(minutes=15),
                expires_at=t0 + timedelta(hours=3),
            )
        )
        for i in range(210):
            session.add(
                MarketCandle(
                    symbol_id=sym_id,
                    timeframe="M15",
                    open_time=t0 - timedelta(minutes=15 * (210 - i)),
                    open=Decimal("2000"),
                    high=Decimal("2001"),
                    low=Decimal("1999"),
                    close=Decimal("2000.5"),
                    tick_volume=100,
                    is_complete=True,
                )
            )
            session.add(
                MarketCandle(
                    symbol_id=sym_id,
                    timeframe="H1",
                    open_time=t0 - timedelta(hours=210 - i),
                    open=Decimal("2000"),
                    high=Decimal("2002"),
                    low=Decimal("1998"),
                    close=Decimal("2001"),
                    tick_volume=100,
                    is_complete=True,
                )
            )
        session.commit()

    class HealthyGateway:
        def get_tick(self, symbol: str) -> Tick:
            return Tick(
                symbol=symbol,
                bid=Decimal("2002.00"),
                ask=Decimal("2002.40"),
                timestamp=t0,
            )

        def get_symbol_specification(self, symbol: str) -> SymbolSpecification:
            return _spec(symbol)

        def get_account_snapshot(self) -> AccountSnapshot:
            return AccountSnapshot(
                equity=Decimal("10000"),
                balance=Decimal("10000"),
                free_margin=Decimal("10000"),
            )

    runner = MarketDataProcess(
        HealthyGateway(),  # type: ignore[arg-type]
        {"XAUUSD": "XAUUSD"},
        database_url="sqlite+pysqlite:///:memory:",
    )
    with patch(
        "app.market_data.runner.session_scope",
        side_effect=lambda *a, **kw: Session(engine),
    ):
        # Must skip because active SENT signal is still in-flight
        assert runner.evaluate_signals(now=t0) == []


def test_paper_trading_telegram_dashboard_consistency_and_historical_outcomes(
    monkeypatch,
) -> None:
    engine, sym_id, strat_id = _setup_paper_db()
    session_factory = sessionmaker(bind=engine, future=True)
    _dashboard_cache.clear()
    monkeypatch.setattr("app.api.dashboard._dashboard_session", session_factory)

    t0 = datetime(2026, 11, 26, 8, 0, tzinfo=UTC)
    with Session(engine) as session:
        # 1. Versioned WIN signal (SENT), replayed in an isolated database.
        win_sig = Signal(
            symbol_id=sym_id,
            strategy_id=strat_id,
            timeframe="M15",
            direction="BUY",
            status="SENT",
            idempotency_key="hist-win",
            entry_min=Decimal("2000.00"),
            entry_max=Decimal("2000.00"),
            stop_loss=Decimal("1995.00"),
            take_profit=Decimal("2010.00"),
            take_profit_1=Decimal("2010.00"),
            performance_metadata={
                "partial_tp_allocations": ["1", "0", "0"],
                "breakeven_mode": "NONE",
                "simulation_plan": {
                    "version": "causal-v2",
                    "entry_type": "PRICE_TOUCH",
                    "quote_model": "BID_FIXED_SPREAD_ESTIMATE",
                    "spread_price": "0",
                    "slippage_price_per_fill": "0",
                    "commission_r_round_trip": "0",
                    "risk_usd": "500",
                    "trailing": "NONE",
                },
            },
            risk_reward=Decimal("2.00"),
            confidence=Decimal("0.90"),
            strategy_name="EMA_PULLBACK",
            trading_session="LONDON",
            generated_at=t0,
            expires_at=t0 + timedelta(hours=3),
        )
        # 2. Historical REJECTED signal (must never appear in performance)
        rej_sig = Signal(
            symbol_id=sym_id,
            strategy_id=strat_id,
            timeframe="M15",
            direction="SELL",
            status="REJECTED",
            idempotency_key="hist-rej",
            entry_min=Decimal("2000.00"),
            entry_max=Decimal("2000.00"),
            stop_loss=Decimal("2005.00"),
            take_profit=Decimal("1990.00"),
            risk_reward=Decimal("2.00"),
            confidence=Decimal("0.40"),
            generated_at=t0,
            expires_at=t0 + timedelta(hours=3),
        )
        session.add_all([win_sig, rej_sig])
        session.flush()

        session.add(
            NotificationDelivery(
                event_key=f"new-signal:{win_sig.id}:42",
                event_type="NEW_SIGNAL",
                signal_id=win_sig.id,
                chat_id="42",
                telegram_message_id=9001,
                status="SENT",
                attempts=1,
                sent_at=t0,
                created_at=t0,
            )
        )
        session.add_all(
            [
                MarketCandle(
                    symbol_id=sym_id,
                    timeframe="M15",
                    open_time=t0,
                    open=Decimal("2000.00"),
                    high=Decimal("2002.00"),
                    low=Decimal("1999.50"),
                    close=Decimal("2001.00"),
                    tick_volume=180,
                    is_complete=True,
                ),
                MarketCandle(
                    symbol_id=sym_id,
                    timeframe="M15",
                    open_time=t0 + timedelta(minutes=15),
                    open=Decimal("2001.00"),
                    high=Decimal("2016.00"),
                    low=Decimal("2000.50"),
                    close=Decimal("2015.50"),
                    tick_volume=200,
                    is_complete=True,
                ),
            ]
        )
        session.commit()

        created = evaluate_expired_signals(session, now=t0 + timedelta(hours=1))
        session.commit()
        assert created == 1
        win_sig_id = win_sig.id

    perf = get_performance(source="SIMULATED")
    assert perf.total_entered == 1  # REJECTED excluded
    assert perf.total_closed == 1
    assert perf.wins == 1

    trades = list_performance_trades(source="SIMULATED")
    assert len(trades) == 1
    assert trades[0].signal_id == win_sig_id
    assert trades[0].outcome == "WIN"

    sig_page = list_signals(deduplicate=False)
    assert sig_page.total == 2

    notif_hist = get_notification_history(limit=10)
    assert notif_hist.total == 1
    assert notif_hist.items[0].signal_id == win_sig_id
    assert notif_hist.items[0].status == "SENT"
