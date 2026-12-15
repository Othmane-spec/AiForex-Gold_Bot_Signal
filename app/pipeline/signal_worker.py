"""End-to-end signal generation, AI consensus, risk gating, and Telegram (GAP-01)."""

import logging
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

import pandas as pd
from sqlalchemy.orm import Session

from app.ai.consensus_engine import ConsensusResult
from app.ai.consensus_persistence import ConsensusPersistenceService
from app.ai.orchestrator import AIOrchestrator
from app.ai.schemas import MarketContext
from app.analysis.indicators import IndicatorConfig
from app.analysis.multi_timeframe import (
    analyze_multi_timeframe,
)
from app.analysis.pullback import (
    detect_bearish_confirmation,
    detect_bullish_confirmation,
    detect_m15_pullback,
)
from app.database.models.entities import Signal
from app.market_data.types import SymbolSpecification
from app.pipeline.deterministic import (
    DeterministicSignalPipeline,
    SignalPipelineInput,
    SignalPipelineResult,
)
from app.risk.risk_engine import RiskEngine
from app.strategies.strategy_engine import StrategyEngine
from app.telegram.notifications import SignalNotificationService
from app.telegram.types import SignalNotification

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class WorkerEvaluationRequest:
    """Inputs required for evaluating one symbol through the end-to-end pipeline."""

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
class WorkerEvaluationResult:
    """Outcome of one end-to-end symbol evaluation."""

    status: str
    reason: str
    deterministic_result: SignalPipelineResult
    consensus: ConsensusResult | None = None
    signal: Signal | None = None
    notifications_sent: int = 0
    validation_mode: str | None = None
    delivery_status: str = "NOT_ATTEMPTED"


class SignalGenerationWorker:
    """Coordinate analysis, deterministic strategy, AI consensus, risk, and Telegram."""

    def __init__(
        self,
        strategy_engine: StrategyEngine,
        risk_engine: RiskEngine,
        *,
        ai_orchestrator: AIOrchestrator | None = None,
        consensus_persistence: ConsensusPersistenceService | None = None,
        notification_service: SignalNotificationService | None = None,
        telegram_chat_ids: tuple[int, ...] = (),
    ) -> None:
        self._pipeline = DeterministicSignalPipeline(strategy_engine, risk_engine)
        self._ai_orchestrator = ai_orchestrator
        self._consensus_persistence = (
            consensus_persistence or ConsensusPersistenceService()
        )
        self._notification_service = notification_service
        self._telegram_chat_ids = telegram_chat_ids

    def retry_failed_notifications(self, session: Session, now: datetime) -> None:
        if self._notification_service is not None and self._telegram_chat_ids:
            self._notification_service.retry_failed(
                session, self._telegram_chat_ids, now
            )

    def process(
        self, request: WorkerEvaluationRequest, session: Session
    ) -> WorkerEvaluationResult:
        """Execute the full end-to-end pipeline for one symbol."""
        # 1. Multi-timeframe analysis & indicators
        analysis = analyze_multi_timeframe(
            request.h1, request.m15, request.indicator_config
        )

        # 2. Automated pullback & confirmation detection (GAP-02)
        m15_pullback = detect_m15_pullback(
            analysis.m15_indicators, analysis.m15, request.indicator_config
        )
        bullish_conf = detect_bullish_confirmation(
            analysis.m15_indicators, request.indicator_config
        )
        bearish_conf = detect_bearish_confirmation(
            analysis.m15_indicators, request.indicator_config
        )

        pipeline_input = SignalPipelineInput(
            symbol=request.symbol,
            symbol_id=request.symbol_id,
            strategy_id=request.strategy_id,
            strategy_name=request.strategy_name,
            h1=request.h1,
            m15=request.m15,
            bid=request.bid,
            ask=request.ask,
            max_spread=request.max_spread,
            min_risk_reward=request.min_risk_reward,
            m15_pullback=m15_pullback,
            bullish_confirmation=bullish_conf,
            bearish_confirmation=bearish_conf,
            news_status=request.news_status,
            account_equity=request.account_equity,
            risk_per_trade=request.risk_per_trade,
            max_risk_per_trade=request.max_risk_per_trade,
            simultaneous_trades=request.simultaneous_trades,
            max_simultaneous_trades=request.max_simultaneous_trades,
            daily_drawdown=request.daily_drawdown,
            max_daily_drawdown=request.max_daily_drawdown,
            symbol_specification=request.symbol_specification,
            prices_are_stale=request.prices_are_stale,
            idempotency_key=request.idempotency_key,
            generated_at=request.generated_at,
            expires_at=request.expires_at,
            indicator_config=request.indicator_config,
            daily_risk_allocated=request.daily_risk_allocated,
            consecutive_losses=request.consecutive_losses,
            cooldown_active=request.cooldown_active,
            commission_per_lot=request.commission_per_lot,
            slippage=request.slippage,
            include_spread_in_sizing=request.include_spread_in_sizing,
        )

        # 3. Deterministic strategy and risk evaluation
        deterministic_result = self._pipeline.evaluate_and_persist(
            pipeline_input, session
        )

        if deterministic_result.strategy.decision not in {"BUY", "SELL"}:
            return WorkerEvaluationResult(
                status="NO_TRADE",
                reason=deterministic_result.strategy.reason,
                deterministic_result=deterministic_result,
            )

        if deterministic_result.risk is None or not deterministic_result.risk.accepted:
            reason = (
                "; ".join(deterministic_result.risk.reasons)
                if deterministic_result.risk
                else "risk assessment unavailable"
            )
            return WorkerEvaluationResult(
                status="RISK_REJECTED",
                reason=reason,
                deterministic_result=deterministic_result,
                signal=deterministic_result.signal,
            )

        signal = deterministic_result.signal
        consensus_result: ConsensusResult | None = None

        # 4. AI Consensus Evaluation (if orchestrator is configured)
        if self._ai_orchestrator is not None:
            strategy_decision = deterministic_result.strategy
            context = MarketContext(
                symbol=request.symbol,
                timeframe="M15",
                h1_context={
                    "trend": analysis.h1.trend,
                    "swing_high": analysis.h1.swing_high,
                    "swing_low": analysis.h1.swing_low,
                    "bos": analysis.h1.bos,
                    "choch": analysis.h1.choch,
                    "support": analysis.h1.support,
                    "resistance": analysis.h1.resistance,
                    "liquidity_sweep": analysis.h1.liquidity_sweep,
                },
                m15_context={
                    "trend": analysis.m15.trend,
                    "swing_high": analysis.m15.swing_high,
                    "swing_low": analysis.m15.swing_low,
                    "bos": analysis.m15.bos,
                    "choch": analysis.m15.choch,
                    "support": analysis.m15.support,
                    "resistance": analysis.m15.resistance,
                    "liquidity_sweep": analysis.m15.liquidity_sweep,
                },
                current_bid=request.bid,
                current_ask=request.ask,
                strategy_version="1.0.0",
                deterministic_setup={
                    "strategy": strategy_decision.strategy_name
                    or request.strategy_name,
                    "direction": strategy_decision.direction,
                    "market_regime": strategy_decision.market_regime,
                    "trading_session": strategy_decision.trading_session,
                    "confluence_score": strategy_decision.confidence_score,
                    "entry_zone": {
                        "min": str(strategy_decision.entry_min),
                        "max": str(strategy_decision.entry_max),
                    },
                    "stop_loss": str(strategy_decision.stop_loss),
                    "take_profit": str(strategy_decision.take_profit),
                    "risk_reward": str(strategy_decision.risk_reward),
                    "m15_pullback": m15_pullback,
                    "bullish_confirmation": bullish_conf,
                    "bearish_confirmation": bearish_conf,
                    "reasons": (
                        list(strategy_decision.detailed_reasons)
                        if strategy_decision.detailed_reasons
                        else [strategy_decision.reason]
                    ),
                },
            )
            orchestration = self._ai_orchestrator.analyze(context)
            persisted = self._consensus_persistence.evaluate_and_persist(
                orchestration,
                session,
                signal_id=signal.id if signal else None,
                expected_symbol=request.symbol,
                expected_timeframe="M15",
                deterministic_direction=deterministic_result.strategy.direction,
                risk_assessment=deterministic_result.risk,
                occurred_at=request.generated_at,
            )
            consensus_result = persisted.consensus

            if consensus_result.decision != "CANDIDATE":
                # Mandatory AI validation failed (provider failure, invalid response,
                # or deliberate NO_TRADE) — fail closed and reject the signal.
                if signal is not None:
                    signal.status = "REJECTED"
                    session.flush()
                return WorkerEvaluationResult(
                    status="AI_REJECTED",
                    reason=f"AI consensus rejected: {consensus_result.reason}",
                    deterministic_result=deterministic_result,
                    consensus=consensus_result,
                    signal=signal,
                )

        validation_mode = "DETERMINISTIC_ONLY"
        if consensus_result is not None:
            validation_mode = (
                "DUAL_AI" if len(consensus_result.responses) >= 2 else "SINGLE_AI"
            )

        # 5. Telegram Dispatch
        notifications_sent = 0
        if (
            self._notification_service is not None
            and self._telegram_chat_ids
            and signal is not None
        ):
            notification = SignalNotification(
                signal_id=signal.id,
                symbol=request.symbol,
                direction=signal.direction,
                timeframe=signal.timeframe,
                entry_min=signal.entry_min,
                entry_max=signal.entry_max,
                stop_loss=signal.stop_loss,
                take_profit=signal.take_profit,
                risk_reward=signal.risk_reward,
                market_context=f"H1 {analysis.h1.trend} | M15 {analysis.m15.trend}",
                ai_consensus=(
                    consensus_result.reason
                    if consensus_result
                    else "Deterministic only"
                ),
                risk_validation=f"Size: {deterministic_result.risk.position_size} lots",
                generated_at=signal.generated_at,
                expires_at=signal.expires_at,
                strategy_name=deterministic_result.strategy.strategy_name,
                market_regime=deterministic_result.strategy.market_regime,
                confidence_score=deterministic_result.strategy.confidence_score,
                reasons=deterministic_result.strategy.detailed_reasons,
                trading_session=deterministic_result.strategy.trading_session,
                take_profit_1=deterministic_result.strategy.take_profit_1,
                take_profit_2=deterministic_result.strategy.take_profit_2,
                take_profit_3=deterministic_result.strategy.take_profit_3,
                rr_1=deterministic_result.strategy.rr_1,
                rr_2=deterministic_result.strategy.rr_2,
                rr_3=deterministic_result.strategy.rr_3,
                partial_tp_allocations=deterministic_result.strategy.partial_tp_allocations,
                trade_management_notes=deterministic_result.strategy.trade_management_notes,
                validation_mode=validation_mode,
            )
            for chat_id in self._telegram_chat_ids:
                try:
                    self._notification_service.send_signal(
                        chat_id, notification, session=session
                    )
                    notifications_sent += 1
                except Exception as exc:
                    logger.exception(
                        "failed to send signal %s notification to chat %s: %s",
                        signal.id,
                        chat_id,
                        exc,
                    )

        if (
            self._notification_service is not None
            and self._telegram_chat_ids
            and signal is not None
            and notifications_sent != len(self._telegram_chat_ids)
        ):
            return WorkerEvaluationResult(
                status="TELEGRAM_FAILED",
                reason=(
                    f"signal validated but delivered to {notifications_sent}/"
                    f"{len(self._telegram_chat_ids)} Telegram chats"
                ),
                deterministic_result=deterministic_result,
                consensus=consensus_result,
                signal=signal,
                notifications_sent=notifications_sent,
                validation_mode=validation_mode,
                delivery_status="PARTIAL" if notifications_sent else "FAILED",
            )

        if (
            signal is not None
            and self._notification_service is not None
            and self._telegram_chat_ids
            and notifications_sent == len(self._telegram_chat_ids)
        ):
            signal.status = "SENT"
            session.flush()

        delivered = notifications_sent > 0
        return WorkerEvaluationResult(
            status="SIGNAL_DISPATCHED" if delivered else "SIGNAL_VALIDATED",
            reason=f"Signal validated in {validation_mode} mode",
            deterministic_result=deterministic_result,
            consensus=consensus_result,
            signal=signal,
            notifications_sent=notifications_sent,
            validation_mode=validation_mode,
            delivery_status="COMPLETE" if delivered else "DISABLED",
        )
