"""Strategy Engine: multi-strategy evaluation, regime matching, and arbitration."""

import logging
from decimal import Decimal

from app.analysis.ta_engine import MarketAnalysis
from app.strategies.base_strategy import Strategy, StrategyContext, StrategyDecision
from app.strategies.breakout_retest import BreakoutRetestStrategy
from app.strategies.confluence_engine import ConfluenceEngine, ConfluenceScore
from app.strategies.ema_pullback import EMAPullbackStrategy
from app.strategies.liquidity_sweep_mss import LiquiditySweepMSSStrategy

logger = logging.getLogger(__name__)


class MultiStrategyEngine:
    """Orchestrate multi-strategy evaluation by regime compatibility and confluence."""

    name = "MULTI_STRATEGY"
    version = "1.0.0"

    def __init__(
        self,
        strategies: tuple[Strategy, ...] | None = None,
        confluence_engine: ConfluenceEngine | None = None,
        *,
        enabled_strategies: frozenset[str] | None = None,
        min_sl_atr_multiple: Decimal = Decimal("0"),
        min_h1_adx: float = 0.0,
    ) -> None:
        self._strategies = strategies or (
            EMAPullbackStrategy(),
            BreakoutRetestStrategy(),
            LiquiditySweepMSSStrategy(),
        )
        self._confluence = confluence_engine or ConfluenceEngine()
        self._enabled_strategies = (
            frozenset(name.upper() for name in enabled_strategies)
            if enabled_strategies is not None
            else None
        )
        self._min_sl_atr_multiple = min_sl_atr_multiple
        self._min_h1_adx = min_h1_adx

    def evaluate(self, context: StrategyContext) -> StrategyDecision:
        """Evaluate all strategies if market analysis is present."""
        if context.market_analysis is None:
            return StrategyDecision(
                decision="NO_TRADE",
                symbol=context.symbol,
                direction=None,
                reason="market analysis is required for multi-strategy evaluation",
            )
        return self.evaluate_all(context, context.market_analysis)

    def evaluate_all(
        self,
        context: StrategyContext,
        analysis: MarketAnalysis,
    ) -> StrategyDecision:
        """Evaluate all eligible strategies and select the best setup."""
        h1_regime = analysis.h1_regime.regime
        candidates: list[tuple[StrategyDecision, ConfluenceScore]] = []

        # Update context with the market analysis object and guaranteed Decimal prices
        d_bid = Decimal(str(context.bid))
        d_ask = Decimal(str(context.ask))
        enriched_context = StrategyContext(
            symbol=context.symbol,
            timeframe=context.timeframe,
            bid=d_bid,
            ask=d_ask,
            spread=d_ask - d_bid,
            max_spread=context.max_spread,
            atr=context.atr,
            min_risk_reward=context.min_risk_reward,
            h1_structure=analysis.h1_structure,
            m15_structure=analysis.m15_structure,
            m15_close=context.m15_close,
            m15_pullback=context.m15_pullback,
            bullish_confirmation=context.bullish_confirmation,
            bearish_confirmation=context.bearish_confirmation,
            news_status=context.news_status,
            duplicate_setup=context.duplicate_setup,
            market_analysis=analysis,
            session_context=context.session_context,
        )

        if self._min_h1_adx > 0 and analysis.h1_regime.trend_strength_adx < (
            self._min_h1_adx
        ):
            logger.info(
                "[%s] skipped evaluation — H1 ADX %.2f below minimum %.2f",
                context.symbol,
                analysis.h1_regime.trend_strength_adx,
                self._min_h1_adx,
            )
            return StrategyDecision(
                decision="NO_TRADE",
                symbol=context.symbol,
                direction=None,
                reason=(
                    f"H1 trend strength ADX {analysis.h1_regime.trend_strength_adx:.1f}"
                    f" is below minimum {self._min_h1_adx:.1f}"
                ),
                market_regime=h1_regime,
            )

        for strat in self._strategies:
            if (
                self._enabled_strategies is not None
                and strat.name.upper() not in self._enabled_strategies
            ):
                logger.info(
                    "[%s] strategy %s DISABLED by configuration",
                    context.symbol,
                    strat.name,
                )
                continue
            # Check strategy compatibility with the prevailing market regime
            if not self._is_strategy_compatible(strat.name, h1_regime):
                logger.info(
                    "[%s] strategy %s SKIPPED — incompatible with regime %s",
                    context.symbol,
                    strat.name,
                    h1_regime,
                )
                continue

            try:
                decision = strat.evaluate(enriched_context)
            except Exception:
                logger.exception(
                    "[%s] strategy %s CRASHED during evaluation",
                    context.symbol,
                    strat.name,
                )
                continue

            logger.info(
                "[%s] strategy %s → %s  reason=%s",
                context.symbol,
                strat.name,
                decision.decision,
                decision.reason,
            )

            if (
                decision.decision in {"BUY", "SELL"}
                and decision.risk_reward is not None
            ):
                if self._min_sl_atr_multiple > 0 and decision.stop_loss is not None:
                    exec_entry = (
                        d_ask if decision.decision == "BUY" else d_bid
                    )
                    sl_distance = abs(exec_entry - decision.stop_loss)
                    min_sl_distance = context.atr * self._min_sl_atr_multiple
                    if context.atr > 0 and sl_distance < min_sl_distance:
                        logger.info(
                            "[%s] strategy %s REJECTED — SL distance %.2f < %.2fx ATR "
                            "(%.2f)",
                            context.symbol,
                            strat.name,
                            sl_distance,
                            self._min_sl_atr_multiple,
                            min_sl_distance,
                        )
                        continue
                # Score the candidate with the Confluence Engine
                confluence = self._confluence.evaluate(
                    direction=decision.decision,
                    strategy_name=strat.name,
                    market_analysis=analysis,
                    risk_reward=decision.risk_reward,
                    spread=enriched_context.spread,
                )
                logger.info(
                    "[%s] strategy %s confluence score: %d/100 (%s)",
                    context.symbol,
                    strat.name,
                    confluence.total_score,
                    confluence.quality_grade,
                )
                candidates.append((decision, confluence))

        if not candidates:
            return StrategyDecision(
                decision="NO_TRADE",
                symbol=context.symbol,
                direction=None,
                reason="no strategy triggered a valid setup in the current regime",
                market_regime=h1_regime,
            )

        # Sort by confluence score descending
        candidates.sort(key=lambda item: item[1].total_score, reverse=True)
        best_decision, best_confluence = candidates[0]

        # Keep the score of the strongest setup when none meets the threshold.
        if best_confluence.total_score < ConfluenceEngine.ACCEPTABLE_THRESHOLD:
            return StrategyDecision(
                decision="NO_TRADE",
                symbol=context.symbol,
                direction=None,
                reason=(
                    f"confluence score {best_confluence.total_score}/100 is below "
                    f"minimum threshold {ConfluenceEngine.ACCEPTABLE_THRESHOLD}"
                ),
                confidence_score=best_confluence.total_score,
                strategy_name=best_decision.strategy_name,
                market_regime=h1_regime,
            )

        directions = {
            decision.decision
            for decision, confluence in candidates
            if confluence.total_score >= ConfluenceEngine.ACCEPTABLE_THRESHOLD
        }
        if "BUY" in directions and "SELL" in directions:
            return StrategyDecision(
                decision="NO_TRADE",
                symbol=context.symbol,
                direction=None,
                reason="conflicting directional signals detected across strategies",
                market_regime=h1_regime,
            )

        # Merge confluence details into decision
        grade = best_confluence.quality_grade
        combined_reasons = best_decision.detailed_reasons + (
            f"Confluence Score: {best_confluence.total_score}/100 ({grade})",
        )

        return StrategyDecision(
            decision=best_decision.decision,
            symbol=best_decision.symbol,
            direction=best_decision.direction,
            reason=best_decision.reason,
            entry_min=best_decision.entry_min,
            entry_max=best_decision.entry_max,
            stop_loss=best_decision.stop_loss,
            take_profit=best_decision.take_profit,
            risk_reward=best_decision.risk_reward,
            strategy_name=best_decision.strategy_name,
            market_regime=h1_regime,
            confidence_score=best_confluence.total_score,
            detailed_reasons=combined_reasons,
            trading_session=best_decision.trading_session,
            take_profit_1=best_decision.take_profit_1,
            take_profit_2=best_decision.take_profit_2,
            take_profit_3=best_decision.take_profit_3,
            rr_1=best_decision.rr_1,
            rr_2=best_decision.rr_2,
            rr_3=best_decision.rr_3,
            partial_tp_allocations=best_decision.partial_tp_allocations,
            trade_management_notes=best_decision.trade_management_notes,
        )

    @staticmethod
    def _is_strategy_compatible(strategy_name: str, h1_regime: str) -> bool:
        """Filter strategies by regime compatibility.

        Liquidity Sweep + MSS is a reversal strategy and can fire in any regime
        including HIGH_VOLATILITY (sweeps often happen in volatile conditions).
        """
        if strategy_name == "EMA_PULLBACK":
            # Trend-following only works in established trends
            return h1_regime in {"BULLISH_TREND", "BEARISH_TREND"}

        if strategy_name == "BREAKOUT_RETEST":
            # Breakouts can occur out of RANGING or during TREND continuation breaks
            return h1_regime in {
                "RANGING",
                "BULLISH_TREND",
                "BEARISH_TREND",
                "LOW_VOLATILITY",
            }

        if strategy_name == "LIQUIDITY_SWEEP_MSS":
            # Liquidity sweeps can occur in any market condition including volatility
            return True

        # Unknown strategies: allow in trending and ranging, block in uncertain
        return h1_regime not in {"UNCERTAIN"}
