"""Deterministic analysis, strategy, risk, and persistence pipeline."""

from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from uuid import UUID

import pandas as pd
from sqlalchemy.orm import Session

from app.analysis.indicators import IndicatorConfig
from app.analysis.multi_timeframe import (
    MultiTimeframeAnalysis,
    analyze_multi_timeframe,
)
from app.analysis.ta_engine import TechnicalAnalysisEngine
from app.database.models.entities import Signal
from app.database.repositories import RiskAssessmentRepository, SignalRepository
from app.market_data.types import SymbolSpecification
from app.risk.risk_engine import RiskEngine
from app.risk.take_profit_engine import AdvancedTakeProfitEngine
from app.risk.types import RiskAssessment, RiskContext
from app.sessions.session_engine import TradingSessionEngine
from app.sessions.types import SessionKind
from app.strategies.base_strategy import StrategyContext, StrategyDecision
from app.strategies.strategy_engine import StrategyEngine


@dataclass(frozen=True, slots=True)
class SignalPipelineInput:
    """All external values required for one deterministic evaluation."""

    symbol: str
    symbol_id: UUID
    strategy_id: UUID
    strategy_name: str
    h1: pd.DataFrame
    m15: pd.DataFrame
    bid: Decimal
    ask: Decimal
    max_spread: Decimal
    min_risk_reward: Decimal
    m15_pullback: bool
    bullish_confirmation: bool
    bearish_confirmation: bool
    news_status: str
    account_equity: Decimal
    risk_per_trade: Decimal
    max_risk_per_trade: Decimal
    simultaneous_trades: int
    max_simultaneous_trades: int
    daily_drawdown: Decimal
    max_daily_drawdown: Decimal
    symbol_specification: SymbolSpecification
    prices_are_stale: bool
    idempotency_key: str
    generated_at: datetime
    expires_at: datetime
    indicator_config: IndicatorConfig = IndicatorConfig()
    daily_risk_allocated: Decimal = Decimal("0")
    consecutive_losses: int = 0
    cooldown_active: bool = False
    commission_per_lot: Decimal = Decimal("0")
    slippage: Decimal = Decimal("0")
    include_spread_in_sizing: bool = False


@dataclass(frozen=True, slots=True)
class SignalPipelineResult:
    """Audit-friendly output of one deterministic evaluation."""

    analysis: MultiTimeframeAnalysis
    strategy: StrategyDecision
    risk: RiskAssessment | None
    signal: Signal | None = None


class DeterministicSignalPipeline:
    """Enforce analysis, strategy, and risk ordering without external AI."""

    def __init__(self, strategy_engine: StrategyEngine, risk_engine: RiskEngine):
        self._strategy_engine = strategy_engine
        self._risk_engine = risk_engine
        self._session_engine = TradingSessionEngine()
        self._take_profit_engine = AdvancedTakeProfitEngine()

    def evaluate(self, values: SignalPipelineInput) -> SignalPipelineResult:
        """Evaluate a setup and never assess risk for a NO_TRADE decision."""
        analysis = analyze_multi_timeframe(
            values.h1, values.m15, values.indicator_config
        )
        atr_column = f"atr_{values.indicator_config.atr_period}"
        atr_value = analysis.m15_indicators[atr_column].iloc[-1]
        if pd.isna(atr_value):
            raise ValueError("latest M15 ATR is unavailable")
        atr = Decimal(str(atr_value))
        session_context = self._session_engine.build_context(
            values.m15,
            values.generated_at,
            atr=atr,
            news_blackout=values.news_status.upper() != "CLEAR",
        )

        ta_engine = TechnicalAnalysisEngine(values.indicator_config)
        market_analysis = ta_engine.analyze(
            symbol=values.symbol,
            h1_candles=values.h1,
            m15_candles=values.m15,
            bid=values.bid,
            ask=values.ask,
            generated_at=values.generated_at,
        )

        strategy = self._strategy_engine.evaluate(
            values.strategy_name,
            StrategyContext(
                symbol=values.symbol,
                timeframe="M15",
                bid=values.bid,
                ask=values.ask,
                spread=values.ask - values.bid,
                max_spread=values.max_spread,
                atr=atr,
                min_risk_reward=values.min_risk_reward,
                h1_structure=analysis.h1,
                m15_structure=analysis.m15,
                m15_close=Decimal(str(values.m15["close"].iloc[-1])),
                m15_pullback=values.m15_pullback,
                bullish_confirmation=values.bullish_confirmation,
                bearish_confirmation=values.bearish_confirmation,
                news_status=values.news_status,
                market_analysis=market_analysis,
                session_context=session_context,
            ),
        )
        if strategy.decision not in {"BUY", "SELL"}:
            return SignalPipelineResult(analysis, strategy, None)
        if (
            strategy.direction is None
            or strategy.entry_min is None
            or strategy.entry_max is None
            or strategy.stop_loss is None
            or strategy.take_profit is None
        ):
            raise ValueError("trade decision is missing required price levels")

        entry_price = (
            strategy.entry_max if strategy.direction == "BUY" else strategy.entry_min
        )
        asian = session_context.metrics_for(SessionKind.ASIAN)
        plan = self._take_profit_engine.calculate(
            direction=strategy.direction,
            entry=entry_price,
            stop_loss=strategy.stop_loss,
            atr=atr,
            tp2_structure=(
                asian.high
                if strategy.direction == "BUY" and asian is not None
                else asian.low
                if asian is not None
                else None
            ),
        )
        strategy = replace(
            strategy,
            take_profit=plan.final_target,
            risk_reward=plan.rr_3 or plan.rr_2,
            trading_session=session_context.current_session.value,
            take_profit_1=plan.take_profit_1,
            take_profit_2=plan.take_profit_2,
            take_profit_3=plan.take_profit_3,
            rr_1=plan.rr_1,
            rr_2=plan.rr_2,
            rr_3=plan.rr_3,
            partial_tp_allocations=plan.partial_tp_allocations,
            trade_management_notes=plan.trade_management_notes,
        )
        risk = self._risk_engine.assess(
            RiskContext(
                direction=strategy.direction or "",
                entry_price=entry_price,
                stop_loss=strategy.stop_loss,
                take_profit=strategy.take_profit,
                account_equity=values.account_equity,
                risk_per_trade=values.risk_per_trade,
                max_risk_per_trade=values.max_risk_per_trade,
                min_risk_reward=values.min_risk_reward,
                simultaneous_trades=values.simultaneous_trades,
                max_simultaneous_trades=values.max_simultaneous_trades,
                daily_drawdown=values.daily_drawdown,
                max_daily_drawdown=values.max_daily_drawdown,
                spread=values.ask - values.bid,
                max_spread=values.max_spread,
                symbol_specification=values.symbol_specification,
                prices_are_stale=values.prices_are_stale,
                daily_risk_allocated=values.daily_risk_allocated,
                consecutive_losses=values.consecutive_losses,
                cooldown_active=values.cooldown_active,
                volatility_valid=(
                    market_analysis.m15_regime.volatility.state != "EXTREME"
                    if market_analysis
                    else True
                ),
                news_blackout=session_context.news_blackout,
                commission_per_lot=values.commission_per_lot,
                slippage=values.slippage,
                include_spread_in_sizing=values.include_spread_in_sizing,
            )
        )
        return SignalPipelineResult(analysis, strategy, risk)

    def evaluate_and_persist(
        self, values: SignalPipelineInput, session: Session
    ) -> SignalPipelineResult:
        """Persist the signal and its risk decision in the caller's transaction."""
        result = self.evaluate(values)
        if result.risk is None:
            return result
        assert result.strategy.direction is not None
        assert result.strategy.entry_min is not None
        assert result.strategy.entry_max is not None
        assert result.strategy.stop_loss is not None
        assert result.strategy.take_profit is not None
        conf_dec = (
            Decimal(str(result.strategy.confidence_score)) / Decimal("100")
            if result.strategy.confidence_score > 0
            else None
        )
        signal = SignalRepository(session).create(
            symbol_id=values.symbol_id,
            strategy_id=values.strategy_id,
            timeframe="M15",
            direction=result.strategy.direction,
            status="VALIDATED" if result.risk.accepted else "REJECTED",
            idempotency_key=values.idempotency_key,
            entry_min=result.strategy.entry_min,
            entry_max=result.strategy.entry_max,
            stop_loss=result.strategy.stop_loss,
            take_profit=result.strategy.take_profit,
            risk_reward=result.risk.risk_reward or Decimal("0"),
            confidence=conf_dec,
            take_profit_1=result.strategy.take_profit_1,
            take_profit_2=result.strategy.take_profit_2,
            take_profit_3=result.strategy.take_profit_3,
            trading_session=result.strategy.trading_session,
            strategy_name=result.strategy.strategy_name,
            performance_metadata={
                "partial_tp_allocations": [
                    str(value) for value in result.strategy.partial_tp_allocations
                ],
                "rr_1": str(result.strategy.rr_1)
                if result.strategy.rr_1 is not None
                else None,
                "rr_2": str(result.strategy.rr_2)
                if result.strategy.rr_2 is not None
                else None,
                "rr_3": str(result.strategy.rr_3)
                if result.strategy.rr_3 is not None
                else None,
                "confidence_score": result.strategy.confidence_score,
                "market_regime": result.strategy.market_regime,
                "confluence_reasons": list(result.strategy.detailed_reasons),
            },
            generated_at=values.generated_at,
            expires_at=values.expires_at,
        )
        RiskAssessmentRepository(session).save(
            signal_id=signal.id,
            decision="APPROVED" if result.risk.accepted else "REJECTED",
            risk_per_trade=values.risk_per_trade,
            position_size=result.risk.position_size,
            monetary_risk=result.risk.monetary_risk,
            reasons=list(result.risk.reasons),
            assessed_at=values.generated_at,
        )
        return SignalPipelineResult(
            result.analysis, result.strategy, result.risk, signal
        )
