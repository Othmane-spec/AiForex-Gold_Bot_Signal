"""Regression tests for audit-driven strategy, AI, risk, and simulation fixes."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.ai.consensus_engine import ConsensusEngine
from app.ai.consensus_persistence import ConsensusPersistenceService
from app.ai.orchestrator import AIOrchestrator
from app.ai.prompt_manager import PromptManager
from app.ai.schemas import AIResponseSchema, MarketContext
from app.analysis.sr_detector import SupportResistanceZone
from app.config import Settings
from app.database.models.base import Base
from app.database.models.entities import (
    AiModelRun,
    MarketCandle,
    PerformanceTrade,
    Signal,
    SignalAnalysis,
    Strategy,
    Symbol,
)
from app.market_data.mt5_connector import BrokerClosedTrade, MetaTrader5Connector
from app.market_data.types import SymbolSpecification
from app.news.provider import ForexFactoryCalendarProvider
from app.performance.mt5_sync import sync_closed_mt5_trades
from app.performance.outcome_engine import (
    OutcomeCandle,
    OutcomeSignal,
    evaluate_simulated_signal,
)
from app.performance.simulation import evaluate_expired_signals
from app.pipeline.signal_worker import SignalGenerationWorker, WorkerEvaluationRequest
from app.risk.risk_engine import RiskEngine
from app.risk.take_profit_engine import AdvancedTakeProfitEngine
from app.strategies.base_strategy import StrategyContext, StrategyDecision
from app.strategies.breakout_retest import BreakoutRetestStrategy
from app.strategies.confluence_engine import ConfluenceEngine
from app.strategies.multi_strategy_engine import MultiStrategyEngine
from app.strategies.strategy_engine import StrategyEngine
from app.strategies.strategy_registry import StrategyRegistry
from app.strategies.trend_pullback import TrendPullbackStrategy
from tests.unit.test_ai import FakeProvider
from tests.unit.test_signal_worker import _analysis
from tests.unit.test_three_strategies import create_mock_market_analysis


class _StaticStrategy:
    def __init__(
        self,
        name: str,
        direction: str = "BUY",
        sl: Decimal = Decimal("1995"),
        rr: Decimal = Decimal("2.5"),
    ) -> None:
        self.name = name
        self.version = "1.0.0"
        self._direction = direction
        self._sl = sl
        self._rr = rr

    def evaluate(self, context: StrategyContext) -> StrategyDecision:
        return StrategyDecision(
            decision=self._direction,
            symbol=context.symbol,
            direction=self._direction,
            reason="static trigger",
            entry_min=context.bid,
            entry_max=context.ask,
            stop_loss=self._sl,
            take_profit=context.ask + Decimal("20"),
            risk_reward=self._rr,
            strategy_name=self.name,
        )


def _strategy_context(analysis, *, atr: str = "10.0") -> StrategyContext:
    return StrategyContext(
        symbol="XAUUSD",
        timeframe="M15",
        bid=Decimal("2000.0"),
        ask=Decimal("2000.2"),
        spread=Decimal("0.2"),
        max_spread=Decimal("0.6"),
        atr=Decimal(atr),
        min_risk_reward=Decimal("2.0"),
        h1_structure=analysis.h1_structure,
        m15_structure=analysis.m15_structure,
        m15_close=Decimal("2000.0"),
        m15_pullback=True,
        bullish_confirmation=True,
        bearish_confirmation=False,
        news_status="CLEAR",
        market_analysis=analysis,
    )


def test_settings_validate_tp_breakeven_mode_and_enabled_strategies() -> None:
    s = Settings(_env_file=None)
    assert s.max_spread_ticks["XAUUSD"] == Decimal("60")
    assert s.tp_breakeven_mode == "TP2"
    assert s.get_enabled_strategies() == frozenset({"EMA_PULLBACK", "BREAKOUT_RETEST"})
    with pytest.raises(ValueError, match="tp_breakeven_mode"):
        Settings(_env_file=None, tp_breakeven_mode="TP9")


def test_breakout_retest_rejects_without_prior_close_on_opposite_side() -> None:
    sr = (
        SupportResistanceZone(
            level_type="RESISTANCE",
            price_level=2020.0,
            price_min=2019.0,
            price_max=2021.0,
            touches=3,
            timeframe="H1",
        ),
    )
    analysis = create_mock_market_analysis(
        trend="BULLISH",
        regime="BULLISH_TREND",
        current_close=2025.0,
        sr_zones=sr,
    )
    # All closes remain above resistance -> no actual breakout occurred.
    m15_ind = analysis.m15_indicators.copy()
    m15_ind.iloc[-2, m15_ind.columns.get_loc("low")] = 2020.5
    m15_ind.iloc[-5, m15_ind.columns.get_loc("tick_volume")] = 350
    patched = analysis.__class__(
        symbol=analysis.symbol,
        h1_regime=analysis.h1_regime,
        m15_regime=analysis.m15_regime,
        h1_structure=analysis.h1_structure,
        m15_structure=analysis.m15_structure,
        h1_indicators=analysis.h1_indicators,
        m15_indicators=m15_ind,
        sr_zones=analysis.sr_zones,
        consolidation=analysis.consolidation,
        liquidity_pools=analysis.liquidity_pools,
        fair_value_gaps=analysis.fair_value_gaps,
        current_bid=analysis.current_bid,
        current_ask=analysis.current_ask,
        current_spread=analysis.current_spread,
        generated_at=analysis.generated_at,
    )
    decision = BreakoutRetestStrategy().evaluate(_strategy_context(patched, atr="5.0"))
    assert decision.decision == "NO_TRADE"


def test_multi_strategy_enforces_enabled_list_sl_atr_and_h1_adx() -> None:
    analysis = create_mock_market_analysis(trend="BULLISH", regime="BULLISH_TREND")
    # 1. Disabled strategy is skipped
    disabled_engine = MultiStrategyEngine(
        strategies=(_StaticStrategy("LIQUIDITY_SWEEP_MSS"),),
        enabled_strategies=frozenset({"EMA_PULLBACK", "BREAKOUT_RETEST"}),
    )
    assert disabled_engine.evaluate(_strategy_context(analysis)).decision == "NO_TRADE"

    # 2. Tight SL (< 1.2 * ATR) is rejected
    tight_sl_engine = MultiStrategyEngine(
        strategies=(_StaticStrategy("EMA_PULLBACK", sl=Decimal("1995")),),
        enabled_strategies=frozenset({"EMA_PULLBACK"}),
        min_sl_atr_multiple=Decimal("1.2"),
    )
    assert (
        tight_sl_engine.evaluate(_strategy_context(analysis, atr="10.0")).decision
        == "NO_TRADE"
    )

    # 3. H1 ADX below minimum is rejected
    adx_engine = MultiStrategyEngine(
        strategies=(_StaticStrategy("EMA_PULLBACK", sl=Decimal("1985")),),
        enabled_strategies=frozenset({"EMA_PULLBACK"}),
        min_h1_adx=50.0,
    )
    res = adx_engine.evaluate(_strategy_context(analysis, atr="10.0"))
    assert res.decision == "NO_TRADE"
    assert "ADX" in res.reason


def test_confluence_engine_measures_spread_ratio_without_free_points() -> None:
    engine = ConfluenceEngine()
    analysis = create_mock_market_analysis(trend="BULLISH", regime="BULLISH_TREND")
    wide = engine.evaluate(
        direction="BUY",
        strategy_name="EMA_PULLBACK",
        market_analysis=analysis,
        risk_reward=Decimal("2.5"),
        spread=Decimal("1.5"),  # 30% of ATR=5.0
    )
    tight = engine.evaluate(
        direction="BUY",
        strategy_name="EMA_PULLBACK",
        market_analysis=analysis,
        risk_reward=Decimal("2.5"),
        spread=Decimal("0.2"),  # 4% of ATR=5.0
    )
    assert wide.spread_score == 0
    assert tight.spread_score == 5


def test_outcome_engine_breakeven_mode_tp2_vs_tp1() -> None:
    start = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    sig = OutcomeSignal(
        direction="BUY",
        entry=Decimal("100"),
        stop_loss=Decimal("90"),
        take_profit_1=Decimal("110"),
        take_profit_2=Decimal("120"),
        take_profit_3=Decimal("130"),
        generated_at=start,
        expires_at=start + timedelta(hours=2),
    )
    # Touches entry, hits TP1, then pulls back to entry (99) without hitting SL (90),
    # then rallies to TP2 & TP3.
    candles = [
        OutcomeCandle(start, Decimal("101"), Decimal("99")),
        OutcomeCandle(start + timedelta(minutes=15), Decimal("111"), Decimal("101")),
        OutcomeCandle(start + timedelta(minutes=30), Decimal("108"), Decimal("99")),
        OutcomeCandle(start + timedelta(minutes=45), Decimal("131"), Decimal("105")),
    ]
    res_tp1 = evaluate_simulated_signal(sig, candles, breakeven_mode="TP1")
    res_tp2 = evaluate_simulated_signal(sig, candles, breakeven_mode="TP2")

    assert res_tp1.realized_r == Decimal("0.40")
    assert res_tp1.outcome == "PARTIAL_WIN"
    assert res_tp2.realized_r == Decimal("1.85")
    assert res_tp2.outcome == "WIN"


def test_take_profit_engine_respects_breakeven_mode_tp2() -> None:
    plan = AdvancedTakeProfitEngine(breakeven_mode="TP2").calculate(
        direction="BUY",
        entry=Decimal("100"),
        stop_loss=Decimal("90"),
        atr=Decimal("5"),
        tp3_structure=Decimal("130"),
    )
    assert plan.breakeven_mode == "TP2"
    assert plan.breakeven_after_tp1 is False
    assert plan.breakeven_after_tp2 is True


def test_evaluate_expired_signals_refuses_pre_generation_entry() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    bar_open = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    gen_at = bar_open + timedelta(seconds=15)  # mimics real hh:mm:15 generation

    with Session(engine) as session:
        sym = Symbol(
            canonical_name="XAUUSD",
            broker_symbol="XAUUSDm",
            instrument_type="metal",
            active=True,
        )
        strat = Strategy(
            name="MULTI_STRATEGY",
            version="1.0.0",
            configuration={},
            active=True,
        )
        session.add_all([sym, strat])
        session.flush()
        sig = Signal(
            symbol_id=sym.id,
            strategy_id=strat.id,
            idempotency_key="bar-floor-test",
            timeframe="M15",
            direction="BUY",
            status="VALIDATED",
            entry_min=Decimal("2000"),
            entry_max=Decimal("2000"),
            stop_loss=Decimal("1990"),
            take_profit=Decimal("2030"),
            take_profit_1=Decimal("2010"),
            take_profit_2=Decimal("2020"),
            take_profit_3=Decimal("2030"),
            risk_reward=Decimal("2.0"),
            generated_at=gen_at,
            expires_at=gen_at + timedelta(minutes=45),
            performance_metadata={
                "partial_tp_allocations": ["0.4", "0.35", "0.25"],
                "breakeven_mode": "TP1",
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
        )
        session.add(sig)
        # Entry is touched ONLY in the active 12:00:00 bar; next bar moves away
        session.add_all(
            [
                MarketCandle(
                    symbol_id=sym.id,
                    timeframe="M15",
                    open_time=bar_open,
                    open=Decimal("2001"),
                    high=Decimal("2005"),
                    low=Decimal("1999"),
                    close=Decimal("2004"),
                    tick_volume=100,
                    spread=10,
                    is_complete=True,
                ),
                MarketCandle(
                    symbol_id=sym.id,
                    timeframe="M15",
                    open_time=bar_open + timedelta(minutes=15),
                    open=Decimal("2005"),
                    high=Decimal("2031"),
                    low=Decimal("2004"),
                    close=Decimal("2030"),
                    tick_volume=100,
                    spread=10,
                    is_complete=True,
                ),
            ]
        )
        session.commit()

        evaluate_expired_signals(session)
        trade = session.scalar(select(PerformanceTrade))
        assert trade is not None
        assert trade.status == "AMBIGUOUS"
        assert trade.outcome == "AMBIGUOUS"
        assert trade.realized_r is None


def test_ai_shadow_mode_strips_anchoring_and_persists_model_runs() -> None:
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
            name="trend_pullback", version="1.0.0", configuration={}, active=True
        )
        session.add_all([sym, strat])
        session.commit()
        sym_id, strat_id = sym.id, strat.id

    class RejectingProvider(FakeProvider):
        def analyze(self, prompt: str) -> AIResponseSchema:
            self.prompts.append(prompt)
            return AIResponseSchema(
                symbol="XAUUSD",
                timeframe="M15",
                direction="NEUTRAL",
                market_bias="NEUTRAL",
                trend_confirmation=False,
                structure_confirmation=False,
                entry_zone={"min": "0", "max": "0"},
                stop_loss=Decimal("0"),
                take_profit=Decimal("0"),
                confidence=0.4,
                reasoning=["independent objection"],
                invalidation_conditions=["break above 2020"],
                decision="NO_TRADE",
            )

    p1 = RejectingProvider("nvidia", model="m-a")
    p2 = RejectingProvider("nvidia", model="m-b")
    worker = SignalGenerationWorker(
        StrategyEngine(
            StrategyRegistry({TrendPullbackStrategy.name: TrendPullbackStrategy()})
        ),
        RiskEngine(),
        ai_orchestrator=AIOrchestrator((p1, p2)),
        consensus_persistence=ConsensusPersistenceService(ConsensusEngine()),
        ai_shadow_mode=True,
    )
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
    req = WorkerEvaluationRequest(
        symbol="XAUUSD",
        symbol_id=sym_id,
        strategy_id=strat_id,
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
        idempotency_key="shadow-test-1",
        generated_at=datetime(2026, 1, 1, tzinfo=UTC),
        expires_at=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=45),
        news_context={"status": "CLEAR", "risk_score": 0},
    )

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

            assert result.status == "SIGNAL_VALIDATED"
            assert result.validation_mode == "DETERMINISTIC_WITH_AI_SHADOW"
            assert result.signal is not None
            assert result.signal.status == "VALIDATED"
            assert result.signal.performance_metadata["ai_shadow_decision"] == (
                "NO_TRADE"
            )
            assert len(session.scalars(select(SignalAnalysis)).all()) == 2
            assert len(session.scalars(select(AiModelRun)).all()) == 2

    prompt_ctx_raw = p1.prompts[0].split("MARKET_CONTEXT=", 1)[1]
    ctx = json.loads(prompt_ctx_raw)
    assert "confluence_score" not in ctx["deterministic_setup"]
    assert "reasons" not in ctx["deterministic_setup"]
    assert ctx["market_metrics"] is not None
    assert ctx["news_context"]["status"] == "CLEAR"
    assert PromptManager.version == "2.0.0"
    assert MarketContext.model_validate(ctx).strategy_version == "2.0.0"


def test_mt5_connector_ignores_stale_weekend_tick_and_caches_live_offset() -> None:
    # Simulate Saturday 2026-12-19 13:45 UTC with a tick frozen at Friday 22:00 UTC.
    sat_now = datetime(2026, 12, 19, 13, 45, tzinfo=UTC).timestamp()
    fri_tick = datetime(2026, 12, 18, 22, 0, tzinfo=UTC).timestamp()
    fake_mt5 = SimpleNamespace(
        symbol_info_tick=lambda _s: SimpleNamespace(time=fri_tick),
    )
    connector = MetaTrader5Connector()
    connector._mt5 = fake_mt5
    with patch("time.time", return_value=sat_now):
        assert connector._broker_utc_offset_seconds("XAUUSD") == 0
        assert connector._cached_utc_offset_seconds is None

    # Simulate Tuesday 12:00 UTC with broker server at UTC+2 (tick is 14:00:05).
    tue_now = datetime(2026, 12, 15, 12, 0, tzinfo=UTC).timestamp()
    tue_tick = tue_now + 2 * 3600 + 5
    fake_mt5_live = SimpleNamespace(
        symbol_info_tick=lambda _s: SimpleNamespace(time=tue_tick),
    )
    connector._mt5 = fake_mt5_live
    with patch("time.time", return_value=tue_now):
        assert connector._broker_utc_offset_seconds("XAUUSD") == 7200
        assert connector._cached_utc_offset_seconds == 7200

    # Later weekend tick reuses cached +2h offset instead of drifting negative.
    connector._mt5 = fake_mt5
    with patch("time.time", return_value=sat_now):
        assert connector._broker_utc_offset_seconds("XAUUSD") == 7200

    # Explicit override always wins.
    override = MetaTrader5Connector(broker_utc_offset_hours=3)
    override._mt5 = fake_mt5
    assert override._broker_utc_offset_seconds("XAUUSD") == 10800


def test_mt5_connector_disables_interval_only_reconciliation() -> None:
    captured: dict[str, datetime] = {}
    exit_utc = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
    offset = 7200

    def fake_history(start: datetime, end: datetime):
        captured["start"] = start
        captured["end"] = end
        return [
            SimpleNamespace(
                position_id=99, entry=0, type=0, price=2000.0, ticket=1, symbol="XAUUSD"
            ),
            SimpleNamespace(
                position_id=99,
                entry=1,
                price=2020.0,
                volume=0.1,
                profit=200.0,
                commission=0.0,
                swap=0.0,
                ticket=2,
                symbol="XAUUSD",
                time=int(exit_utc.timestamp()) + offset,
            ),
        ]

    connector = MetaTrader5Connector(broker_utc_offset_hours=2)
    connector._connected = True
    connector._mt5 = SimpleNamespace(
        terminal_info=lambda: SimpleNamespace(connected=True),
        history_deals_get=fake_history,
        DEAL_ENTRY_IN=0,
        DEAL_ENTRY_OUT=1,
        DEAL_TYPE_BUY=0,
    )
    start = datetime(2026, 12, 15, 0, 0, tzinfo=UTC)
    end = datetime(2026, 12, 16, 0, 0, tzinfo=UTC)
    from app.market_data.errors import MT5ConnectionError

    with pytest.raises(MT5ConnectionError, match="interval-only"):
        connector.get_closed_trades(start, end)
    assert not captured


def test_forex_factory_preserves_zero_and_flags_missing_actuals() -> None:
    provider = ForexFactoryCalendarProvider()
    events = provider._parse_feed_items(
        [
            {
                "title": "Core Retail Sales m/m",
                "country": "USD",
                "date": "2026-12-16T08:30:00-05:00",
                "impact": "High",
                "forecast": "0.0%",
                "previous": 0,
            }
        ]
    )
    assert provider.supports_actual_values is False
    assert len(events) == 1
    assert events[0].forecast_raw == "0.0%"
    assert events[0].forecast_value == Decimal("0.0")
    assert events[0].previous_raw == "0"
    assert events[0].previous_value == Decimal("0")
    assert events[0].actual_raw is None


def test_mt5_sync_does_not_guess_legacy_execution_from_direction_and_time() -> None:
    from app.database.models.entities import UserExecution

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    opened = datetime(2026, 12, 15, 10, 0, tzinfo=UTC)
    closed = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)

    with Session(engine) as session:
        sym = Symbol(
            canonical_name="XAUUSD",
            broker_symbol="XAUUSD",
            instrument_type="metal",
            active=True,
        )
        strat = Strategy(
            name="EMA_PULLBACK", version="1.0.0", configuration={}, active=True
        )
        session.add_all([sym, strat])
        session.flush()
        sig = Signal(
            symbol_id=sym.id,
            strategy_id=strat.id,
            idempotency_key="sell-sync-1",
            timeframe="M15",
            direction="SELL",
            status="EXECUTION_CONFIRMED",
            entry_min=Decimal("2000"),
            entry_max=Decimal("2002"),
            stop_loss=Decimal("2010"),
            take_profit=Decimal("1980"),
            risk_reward=Decimal("2.0"),
            generated_at=opened,
            expires_at=opened + timedelta(minutes=45),
        )
        session.add(sig)
        session.flush()
        session.add(
            UserExecution(
                signal_id=sig.id,
                actor_id="u1",
                status="EXECUTED",
                volume=None,
                entry_price=None,
                broker_ticket=None,
                executed_at=opened,
                execution_metadata={},
            )
        )
        session.commit()

        class FakeSyncGateway:
            def get_closed_trades(self, _s: datetime, _e: datetime):
                return [
                    BrokerClosedTrade(
                        position_id="1",
                        ticket="t-eur",
                        symbol="EURUSD",
                        direction="SELL",
                        entry_price=Decimal("1.1000"),
                        exit_price=Decimal("1.0950"),
                        volume=Decimal("0.1"),
                        pnl=Decimal("50"),
                        closed_at=closed,
                    ),
                    BrokerClosedTrade(
                        position_id="2",
                        ticket="t-xau",
                        symbol="XAUUSD",
                        direction="SELL",
                        entry_price=Decimal("2000"),
                        exit_price=Decimal("1980"),
                        volume=Decimal("0.1"),
                        pnl=Decimal("200"),
                        closed_at=closed,
                    ),
                ]

        imported = sync_closed_mt5_trades(session, FakeSyncGateway(), now=closed)  # type: ignore[arg-type]
        session.commit()
        trade = session.scalar(select(PerformanceTrade))
    assert imported == 0
    assert trade is None
