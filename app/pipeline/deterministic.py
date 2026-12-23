"""Deterministic analysis, strategy, risk, and persistence pipeline."""

from collections.abc import Callable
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
from app.analysis.ta_engine import MarketAnalysis, TechnicalAnalysisEngine
from app.config import get_settings
from app.database.models.entities import Signal
from app.database.repositories import RiskAssessmentRepository, SignalRepository
from app.market_data.types import SymbolSpecification
from app.performance.trade_plan import create_plan_metadata
from app.risk.plan import VERSION as RISK_PLAN_VERSION
from app.risk.plan import round_price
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
    h1_ema200_history: pd.Series | None = None
    m15_ema200_history: pd.Series | None = None
    rr_basis: str = "NET_WEIGHTED"
    account_currency: str = "USD"
    currency_digits: int = 2
    margin_free: Decimal | None = None
    broker_estimate: (
        Callable[[str, Decimal, Decimal, Decimal], tuple[Decimal, Decimal]] | None
    ) = None
    require_broker_checks: bool = False
    portfolio_reasons: tuple[str, ...] = ()
    max_daily_risk_budget: Decimal = Decimal("0.02")
    max_consecutive_losses: int = 3
    risk_account_key: str | None = None
    portfolio_basis: str = "OFFLINE_ESTIMATE"


@dataclass(frozen=True, slots=True)
class SignalPipelineResult:
    """Audit-friendly output of one deterministic evaluation."""

    analysis: MultiTimeframeAnalysis
    strategy: StrategyDecision
    risk: RiskAssessment | None
    signal: Signal | None = None
    market_analysis: MarketAnalysis | None = None


class DeterministicSignalPipeline:
    """Enforce analysis, strategy, and risk ordering without external AI."""

    def __init__(
        self,
        strategy_engine: StrategyEngine,
        risk_engine: RiskEngine,
        *,
        breakeven_mode: str = "TP2",
    ):
        self._strategy_engine = strategy_engine
        self._risk_engine = risk_engine
        self._session_engine = TradingSessionEngine()
        self._take_profit_engine = AdvancedTakeProfitEngine(
            breakeven_mode=breakeven_mode
        )

    def evaluate(self, values: SignalPipelineInput) -> SignalPipelineResult:
        """Evaluate a setup and never assess risk for a NO_TRADE decision."""
        analysis = analyze_multi_timeframe(
            values.h1,
            values.m15,
            values.indicator_config,
            h1_ema200_history=values.h1_ema200_history,
            m15_ema200_history=values.m15_ema200_history,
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
            h1_ema200_history=values.h1_ema200_history,
            m15_ema200_history=values.m15_ema200_history,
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
            return SignalPipelineResult(
                analysis, strategy, None, market_analysis=market_analysis
            )
        if (
            strategy.direction is None
            or strategy.entry_min is None
            or strategy.entry_max is None
            or strategy.stop_loss is None
            or strategy.take_profit is None
        ):
            raise ValueError("trade decision is missing required price levels")

        # Use the same conservative broker grid for risk, saved levels and publication.
        grid = values.symbol_specification.tick_size
        if grid.is_finite() and grid > 0:
            buy = strategy.direction == "BUY"
            strategy = replace(
                strategy,
                entry_min=round_price(strategy.entry_min, grid, up=False),
                entry_max=round_price(strategy.entry_max, grid, up=True),
                stop_loss=round_price(strategy.stop_loss, grid, up=not buy),
            )
        assert (
            strategy.direction is not None
            and strategy.entry_max is not None
            and strategy.entry_min is not None
            and strategy.stop_loss is not None
        )
        entry_price = (
            strategy.entry_max if strategy.direction == "BUY" else strategy.entry_min
        )
        if values.rr_basis == "NET_WEIGHTED":
            structural_plan = self._take_profit_engine.calculate_structural(
                direction=strategy.direction,
                entry=entry_price,
                stop_loss=strategy.stop_loss,
                tick_size=grid,
                h1=values.h1,
                m15=values.m15,
                as_of=values.generated_at,
                spread=values.ask - values.bid,
            )
            if structural_plan is None:
                return SignalPipelineResult(
                    analysis,
                    replace(
                        strategy,
                        decision="NO_TRADE",
                        direction=None,
                        reason="No usable confirmed H1 objective for net weighted RR",
                        entry_min=None,
                        entry_max=None,
                        stop_loss=None,
                        take_profit=None,
                        risk_reward=None,
                    ),
                    None,
                    market_analysis=market_analysis,
                )
            plan = structural_plan
        else:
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
        if grid.is_finite() and grid > 0:
            up = strategy.direction == "SELL"
            rounded_one = round_price(plan.take_profit_1, grid, up=up)
            rounded_two = round_price(plan.take_profit_2, grid, up=up)
            rounded_three = (
                round_price(plan.take_profit_3, grid, up=up)
                if plan.take_profit_3 is not None
                else None
            )
            distance = abs(entry_price - strategy.stop_loss)
            plan = replace(
                plan,
                take_profit_1=rounded_one,
                take_profit_2=rounded_two,
                take_profit_3=rounded_three,
                rr_1=abs(rounded_one - entry_price) / distance,
                rr_2=abs(rounded_two - entry_price) / distance,
                rr_3=abs(rounded_three - entry_price) / distance
                if rounded_three is not None
                else None,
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
                    market_analysis.m15_regime.volatility.atr_relative <= 2.5
                    if market_analysis
                    else True
                ),
                news_blackout=session_context.news_blackout,
                commission_per_lot=values.commission_per_lot,
                slippage=values.slippage,
                include_spread_in_sizing=values.include_spread_in_sizing,
                targets=(plan.take_profit_1, plan.take_profit_2, plan.take_profit_3),
                allocations=plan.partial_tp_allocations,
                breakeven_mode=plan.breakeven_mode,
                entry_min=strategy.entry_min,
                entry_max=strategy.entry_max,
                rr_basis=values.rr_basis,
                account_currency=values.account_currency,
                currency_digits=values.currency_digits,
                margin_free=values.margin_free,
                broker_estimate=values.broker_estimate,
                require_broker_checks=values.require_broker_checks,
                portfolio_reasons=values.portfolio_reasons,
                max_daily_risk_budget=values.max_daily_risk_budget,
                max_consecutive_losses=values.max_consecutive_losses,
            )
        )
        return SignalPipelineResult(
            analysis, strategy, risk, market_analysis=market_analysis
        )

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
        entry_price = (
            result.strategy.entry_max
            if result.strategy.direction == "BUY"
            else result.strategy.entry_min
        )
        m15_atr: Decimal | None = None
        h1_adx: float | None = None
        sl_atr_ratio: str | None = None
        spread_atr_ratio: str | None = None
        if result.market_analysis is not None:
            raw_atr = result.market_analysis.m15_regime.volatility.atr
            h1_adx = result.market_analysis.h1_regime.trend_strength_adx
            if raw_atr > 0:
                m15_atr = Decimal(str(raw_atr))
                sl_atr_ratio = str(
                    (abs(entry_price - result.strategy.stop_loss) / m15_atr).quantize(
                        Decimal("0.01")
                    )
                )
                spread_val = values.ask - values.bid
                spread_atr_ratio = str(
                    (spread_val / m15_atr).quantize(Decimal("0.0001"))
                )
        simulation_plan = None
        if (
            result.risk.accepted
            and values.symbol.upper() == "XAUUSD"
            and values.account_currency == "USD"
        ):
            planned_entry = (
                result.strategy.entry_max
                if result.strategy.direction == "BUY"
                else result.strategy.entry_min
            )
            assert planned_entry is not None and result.strategy.stop_loss is not None
            settings = get_settings()
            simulation_plan = create_plan_metadata(
                spread=values.ask - values.bid,
                slippage=values.slippage,
                commission_per_lot=values.commission_per_lot,
                contract_size=values.symbol_specification.contract_size,
                risk_distance=abs(planned_entry - result.strategy.stop_loss),
                risk_usd=settings.simulation_capital_usd
                * settings.simulation_risk_fraction,
                trailing=result.strategy.take_profit_3 is not None,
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
                "breakeven_mode": self._take_profit_engine.breakeven_mode,
                "simulation_plan": simulation_plan,
                "risk_plan": {
                    "version": RISK_PLAN_VERSION,
                    "rr_basis": result.risk.rr_basis,
                    "final_rr": str(result.risk.plan.final_rr),
                    "gross_weighted_r": str(result.risk.plan.gross_weighted_r),
                    "net_weighted_r": str(result.risk.plan.net_weighted_r),
                    "net_weighted_rr": str(result.risk.plan.net_weighted_rr),
                    "full_stop_net_r": str(result.risk.plan.full_stop_net_r),
                    "partial_then_stop_net_r": [
                        str(x) for x in result.risk.plan.partial_then_stop_net_r
                    ],
                    "currency": result.risk.currency,
                    "monetary_risk_estimated": str(result.risk.monetary_risk)
                    if result.risk.monetary_risk is not None
                    else None,
                    "broker_margin_estimated": str(result.risk.broker_margin)
                    if result.risk.broker_margin is not None
                    else None,
                    "broker_stop_loss_estimated": str(
                        result.risk.broker_stop_loss_money
                    )
                    if result.risk.broker_stop_loss_money is not None
                    else None,
                    "risk_fraction_reserved": str(values.risk_per_trade),
                    "threshold": str(values.min_risk_reward),
                    "account_key": values.risk_account_key,
                    "portfolio_basis": values.portfolio_basis,
                    "daily_drawdown": str(values.daily_drawdown),
                    "daily_risk_already_allocated": str(values.daily_risk_allocated),
                    "size_source": "BROKER_ESTIMATE_NOT_EXECUTION"
                    if values.require_broker_checks
                    else "OFFLINE_ESTIMATE",
                    "exit_lots": [
                        str(result.risk.position_size * allocation)
                        for allocation in result.strategy.partial_tp_allocations
                    ]
                    if values.require_broker_checks
                    and result.risk.position_size is not None
                    else None,
                    "spread_sizing_buffer": str(values.ask - values.bid)
                    if values.include_spread_in_sizing
                    else "0",
                    "slippage_per_fill": str(values.slippage),
                    "commission_round_trip_per_lot": str(values.commission_per_lot),
                    "overnight_swap": "UNKNOWN",
                }
                if result.risk.plan is not None
                else None,
                "trade_management_notes": list(result.strategy.trade_management_notes),
                "atr_m15": str(m15_atr) if m15_atr is not None else None,
                "h1_adx": h1_adx,
                "sl_atr_ratio": sl_atr_ratio,
                "spread_atr_ratio": spread_atr_ratio,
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
            result.analysis,
            result.strategy,
            result.risk,
            signal,
            market_analysis=result.market_analysis,
        )
