"""Strategy 1: EMA Pullback + Trend Following."""

from decimal import Decimal

from app.analysis.ta_engine import MarketAnalysis
from app.strategies.base_strategy import StrategyContext, StrategyDecision


class EMAPullbackStrategy:
    """Trend-following pullback strategy on EMA 20/50 with MTF confirmation."""

    name = "EMA_PULLBACK"
    version = "2.0.0"

    def evaluate(self, context: StrategyContext) -> StrategyDecision:
        """Evaluate deterministic rules for EMA Pullback."""
        analysis: MarketAnalysis | None = context.market_analysis
        if analysis is None:
            # Fallback to standard context checks if no full analysis provided
            return self._fallback_context_evaluate(context)

        # 1. Filter out incompatible regimes
        if analysis.h1_regime.regime in {"RANGING", "HIGH_VOLATILITY", "UNCERTAIN"}:
            return self._no_trade(
                context, f"incompatible H1 regime: {analysis.h1_regime.regime}"
            )

        # 2. Check BUY setup
        if self._is_buy_setup(analysis):
            return self._build_decision(context, analysis, "BUY")

        # 3. Check SELL setup
        if self._is_sell_setup(analysis):
            return self._build_decision(context, analysis, "SELL")

        return self._no_trade(context, "EMA pullback or momentum conditions not met")

    def _is_buy_setup(self, analysis: MarketAnalysis) -> bool:
        """H1 bullish trend & M15 pullback to EMA 20/50 with bullish confirmation."""
        # H1 conditions
        h1_ind = analysis.h1_indicators
        h1_close = float(h1_ind["close"].iloc[-1])
        h1_ema50 = float(h1_ind["ema_50"].iloc[-1])
        h1_ema200 = float(h1_ind["ema_200"].iloc[-1])

        h1_aligned = (
            h1_ema50 > h1_ema200
            and h1_close > h1_ema200
            and analysis.h1_structure.trend == "BULLISH"
        )
        if not h1_aligned:
            return False

        # M15 conditions
        m15_ind = analysis.m15_indicators
        m15_close = float(m15_ind["close"].iloc[-1])
        m15_low = float(m15_ind["low"].iloc[-1])
        m15_open = float(m15_ind["open"].iloc[-1])
        m15_ema20 = (
            float(m15_ind["ema_20"].iloc[-1]) if "ema_20" in m15_ind else m15_close
        )
        m15_ema50 = float(m15_ind["ema_50"].iloc[-1])
        atr_14 = float(m15_ind["atr_14"].iloc[-1])
        rsi_14 = float(m15_ind["rsi_14"].iloc[-1])

        # Price retraces towards EMA 20 or EMA 50 (within 0.75 * ATR)
        near_ema20 = abs(m15_low - m15_ema20) <= 0.75 * atr_14 or (
            m15_low <= m15_ema20 and m15_close >= m15_ema20
        )
        near_ema50 = abs(m15_low - m15_ema50) <= 0.75 * atr_14 or (
            m15_low <= m15_ema50 and m15_close >= m15_ema50
        )
        pullback_detected = near_ema20 or near_ema50

        # RSI momentum confirmation (> 42)
        rsi_confirmed = rsi_14 >= 42.0

        # Bullish confirmation candle (ATR-relative hold near/above EMA20)
        bullish_candle = (
            m15_close >= m15_open and m15_close >= m15_ema20 - 0.1 * atr_14
        )

        return bool(pullback_detected and rsi_confirmed and bullish_candle)

    def _is_sell_setup(self, analysis: MarketAnalysis) -> bool:
        """H1 bearish trend & M15 pullback to EMA 20/50 with bearish confirmation."""
        # H1 conditions
        h1_ind = analysis.h1_indicators
        h1_close = float(h1_ind["close"].iloc[-1])
        h1_ema50 = float(h1_ind["ema_50"].iloc[-1])
        h1_ema200 = float(h1_ind["ema_200"].iloc[-1])

        h1_aligned = (
            h1_ema50 < h1_ema200
            and h1_close < h1_ema200
            and analysis.h1_structure.trend == "BEARISH"
        )
        if not h1_aligned:
            return False

        # M15 conditions
        m15_ind = analysis.m15_indicators
        m15_close = float(m15_ind["close"].iloc[-1])
        m15_high = float(m15_ind["high"].iloc[-1])
        m15_open = float(m15_ind["open"].iloc[-1])
        m15_ema20 = (
            float(m15_ind["ema_20"].iloc[-1]) if "ema_20" in m15_ind else m15_close
        )
        m15_ema50 = float(m15_ind["ema_50"].iloc[-1])
        atr_14 = float(m15_ind["atr_14"].iloc[-1])
        rsi_14 = float(m15_ind["rsi_14"].iloc[-1])

        # Price retraces towards EMA 20 or EMA 50
        near_ema20 = abs(m15_high - m15_ema20) <= 0.75 * atr_14 or (
            m15_high >= m15_ema20 and m15_close <= m15_ema20
        )
        near_ema50 = abs(m15_high - m15_ema50) <= 0.75 * atr_14 or (
            m15_high >= m15_ema50 and m15_close <= m15_ema50
        )
        pullback_detected = near_ema20 or near_ema50

        # RSI momentum confirmation (< 58)
        rsi_confirmed = rsi_14 <= 58.0

        # Bearish confirmation candle (ATR-relative hold near/below EMA20)
        bearish_candle = (
            m15_close <= m15_open and m15_close <= m15_ema20 + 0.1 * atr_14
        )

        return bool(pullback_detected and rsi_confirmed and bearish_candle)

    def _build_decision(
        self,
        context: StrategyContext,
        analysis: MarketAnalysis,
        direction: str,
    ) -> StrategyDecision:
        """Calculate entry, SL with ATR buffer, and TP for minimum 1:2 R:R."""
        atr = context.atr
        atr_buffer = atr * Decimal("0.3")

        if direction == "BUY":
            entry_exec = Decimal(str(context.ask))
            swing_low = analysis.m15_structure.swing_low
            if swing_low is None:
                return self._no_trade(context, "missing structural swing low for SL")
            stop_loss = Decimal(str(swing_low)) - atr_buffer
            risk = entry_exec - stop_loss
            if risk <= Decimal("0"):
                return self._no_trade(context, "invalid BUY risk distance")
            take_profit = entry_exec + risk * max(
                Decimal("2.0"), context.min_risk_reward
            )
            rr = (take_profit - entry_exec) / risk

            return StrategyDecision(
                decision="BUY",
                symbol=context.symbol,
                direction="BUY",
                reason="H1 trend, M15 EMA pullback, and confirmation candle aligned",
                entry_min=Decimal(str(context.bid)),
                entry_max=Decimal(str(context.ask)),
                stop_loss=round(stop_loss, 5),
                take_profit=round(take_profit, 5),
                risk_reward=round(rr, 2),
                strategy_name=self.name,
                market_regime=analysis.h1_regime.regime,
                detailed_reasons=(
                    "H1 bullish trend confirmed (EMA50 > EMA200 & Price > EMA200)",
                    "M15 EMA pullback to key moving average",
                    "RSI momentum confirmed bullish",
                    "Bullish confirmation candle closed",
                ),
            )
        else:
            entry_exec = Decimal(str(context.bid))
            swing_high = analysis.m15_structure.swing_high
            if swing_high is None:
                return self._no_trade(context, "missing structural swing high for SL")
            stop_loss = Decimal(str(swing_high)) + atr_buffer
            risk = stop_loss - entry_exec
            if risk <= Decimal("0"):
                return self._no_trade(context, "invalid SELL risk distance")
            take_profit = entry_exec - risk * max(
                Decimal("2.0"), context.min_risk_reward
            )
            rr = (entry_exec - take_profit) / risk

            return StrategyDecision(
                decision="SELL",
                symbol=context.symbol,
                direction="SELL",
                reason=("H1 bearish trend, M15 EMA pullback, and confirmation aligned"),
                entry_min=Decimal(str(context.bid)),
                entry_max=Decimal(str(context.ask)),
                stop_loss=round(stop_loss, 5),
                take_profit=round(take_profit, 5),
                risk_reward=round(rr, 2),
                strategy_name=self.name,
                market_regime=analysis.h1_regime.regime,
                detailed_reasons=(
                    "H1 bearish trend confirmed (EMA50 < EMA200 & Price < EMA200)",
                    "M15 EMA pullback to key moving average",
                    "RSI momentum confirmed bearish",
                    "Bearish confirmation candle closed",
                ),
            )

    def _fallback_context_evaluate(self, context: StrategyContext) -> StrategyDecision:
        """Evaluate when only standard StrategyContext is present (compatibility)."""
        if (
            context.h1_structure.trend == "BULLISH"
            and context.m15_pullback
            and context.bullish_confirmation
        ):
            swing_low = context.m15_structure.swing_low
            if swing_low is None:
                return self._no_trade(context, "missing structural stop level")
            entry_exec = Decimal(str(context.ask))
            stop_loss = Decimal(str(swing_low)) - context.atr * Decimal("0.3")
            risk = entry_exec - stop_loss
            if risk <= Decimal("0"):
                return self._no_trade(context, "invalid stop loss distance")
            take_profit = entry_exec + risk * max(
                Decimal("2.0"), context.min_risk_reward
            )
            return StrategyDecision(
                decision="BUY",
                symbol=context.symbol,
                direction="BUY",
                reason="H1 trend and M15 pullback aligned",
                entry_min=Decimal(str(context.bid)),
                entry_max=Decimal(str(context.ask)),
                stop_loss=round(stop_loss, 5),
                take_profit=round(take_profit, 5),
                risk_reward=round((take_profit - entry_exec) / risk, 2),
                strategy_name=self.name,
            )
        elif (
            context.h1_structure.trend == "BEARISH"
            and context.m15_pullback
            and context.bearish_confirmation
        ):
            swing_high = context.m15_structure.swing_high
            if swing_high is None:
                return self._no_trade(context, "missing structural stop level")
            entry_exec = Decimal(str(context.bid))
            stop_loss = Decimal(str(swing_high)) + context.atr * Decimal("0.3")
            risk = stop_loss - entry_exec
            if risk <= Decimal("0"):
                return self._no_trade(context, "invalid stop loss distance")
            take_profit = entry_exec - risk * max(
                Decimal("2.0"), context.min_risk_reward
            )
            return StrategyDecision(
                decision="SELL",
                symbol=context.symbol,
                direction="SELL",
                reason="H1 trend and M15 pullback aligned",
                entry_min=Decimal(str(context.bid)),
                entry_max=Decimal(str(context.ask)),
                stop_loss=round(stop_loss, 5),
                take_profit=round(take_profit, 5),
                risk_reward=round((entry_exec - take_profit) / risk, 2),
                strategy_name=self.name,
            )
        return self._no_trade(context, "trend or confirmation conflict")

    @staticmethod
    def _no_trade(context: StrategyContext, reason: str) -> StrategyDecision:
        return StrategyDecision(
            decision="NO_TRADE",
            symbol=context.symbol,
            direction=None,
            reason=reason,
            strategy_name="EMA_PULLBACK",
        )
