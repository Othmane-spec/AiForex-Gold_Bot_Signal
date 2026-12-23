"""Strategy 2: Breakout + Retest."""

from decimal import Decimal

from app.analysis.ta_engine import MarketAnalysis
from app.strategies.base_strategy import StrategyContext, StrategyDecision


class BreakoutRetestStrategy:
    """Detect confirmed S/R breakouts, retest holds, and reject false breakouts."""

    name = "BREAKOUT_RETEST"
    version = "1.0.0"

    def evaluate(self, context: StrategyContext) -> StrategyDecision:
        """Evaluate deterministic rules for Breakout + Retest."""
        analysis: MarketAnalysis | None = context.market_analysis
        if analysis is None or not analysis.sr_zones:
            return self._no_trade(context, "market analysis or S/R zones unavailable")

        # 1. Search for bullish breakout + retest setup
        buy_setup = self._evaluate_bullish_breakout(context, analysis)
        if buy_setup is not None:
            return buy_setup

        # 2. Search for bearish breakout + retest setup
        sell_setup = self._evaluate_bearish_breakout(context, analysis)
        if sell_setup is not None:
            return sell_setup

        return self._no_trade(context, "no confirmed breakout and retest pattern")

    def _evaluate_bullish_breakout(
        self, context: StrategyContext, analysis: MarketAnalysis
    ) -> StrategyDecision | None:
        """Check for resistance breakout, retest hold, and bullish confirmation."""
        m15_ind = analysis.m15_indicators
        if len(m15_ind) < 5:
            return None

        current_close = float(m15_ind["close"].iloc[-1])
        current_open = float(m15_ind["open"].iloc[-1])
        atr_14 = float(m15_ind["atr_14"].iloc[-1])

        # Find broken resistance levels below current close
        resistances = [
            z
            for z in analysis.sr_zones
            if z.level_type == "RESISTANCE" and z.price_level < current_close
        ]
        if not resistances:
            return None

        # Take the nearest broken resistance
        broken_res = max(resistances, key=lambda z: z.price_level)
        res_level = broken_res.price_level

        # Check breakout displacement in recent bars (within last 10 bars)
        recent_bars = m15_ind.iloc[-10:]
        # Require a prior close below resistance so existing trend levels do not
        # masquerade as fresh breakouts.
        prior_closes = m15_ind["close"].iloc[-20:-2]
        if prior_closes.empty or not bool((prior_closes < res_level).any()):
            return None
        highest_close = float(recent_bars["close"].max())
        displacement = highest_close - res_level
        if displacement < 0.4 * atr_14:
            # Displacement too weak to be a confirmed breakout
            return None

        # Reject False Breakout if price closed back below resistance
        recent_closes = recent_bars["close"].tolist()
        for c in recent_closes[-3:-1]:
            if float(c) < res_level - 0.2 * atr_14:
                return None  # Re-entered / false breakout

        # Check Retest: recent bar low tested the level (within 0.5 * ATR)
        recent_lows = [float(val) for val in recent_bars["low"].iloc[-4:]]
        retested = any(abs(val - res_level) <= 0.5 * atr_14 for val in recent_lows)
        if not retested:
            return None

        # Check Volume confirmation if volume data is available
        if "tick_volume" in m15_ind.columns and m15_ind["tick_volume"].sum() > 0:
            avg_vol = float(m15_ind["tick_volume"].iloc[-20:].mean())
            max_recent_vol = float(recent_bars["tick_volume"].max())
            if max_recent_vol < avg_vol * 1.05:
                # Volume too low
                return None

        # Confirmation candle closed green holding above resistance
        if current_close < current_open or current_close < res_level:
            return None

        # Target: Next resistance level or 1:2.5 R:R
        higher_res = [
            z
            for z in analysis.sr_zones
            if z.level_type == "RESISTANCE" and z.price_level > current_close
        ]
        target_res = (
            min(higher_res, key=lambda z: z.price_level).price_level
            if higher_res
            else None
        )

        entry_exec = Decimal(str(context.ask))
        retest_swing_low = min(recent_lows)
        stop_loss = Decimal(str(round(retest_swing_low - 0.3 * atr_14, 5)))
        risk = entry_exec - stop_loss
        if risk <= Decimal("0"):
            return None

        if target_res is not None and Decimal(str(target_res)) > entry_exec:
            take_profit = Decimal(str(round(target_res, 5)))
            rr = (take_profit - entry_exec) / risk
            if rr < Decimal("2.0"):
                take_profit = entry_exec + risk * max(
                    Decimal("2.0"), context.min_risk_reward
                )
                rr = (take_profit - entry_exec) / risk
        else:
            take_profit = entry_exec + risk * max(
                Decimal("2.0"), context.min_risk_reward
            )
            rr = (take_profit - entry_exec) / risk

        return StrategyDecision(
            decision="BUY",
            symbol=context.symbol,
            direction="BUY",
            reason=(
                f"Confirmed breakout above resistance {res_level:.2f} "
                "with successful retest hold"
            ),
            entry_min=Decimal(str(context.bid)),
            entry_max=Decimal(str(context.ask)),
            stop_loss=round(stop_loss, 5),
            take_profit=round(take_profit, 5),
            risk_reward=round(rr, 2),
            strategy_name=self.name,
            market_regime=analysis.h1_regime.regime,
            detailed_reasons=(
                f"Resistance {res_level:.2f} cleanly broken with ATR displacement",
                "Volume confirmed breakout strength",
                "Retest held with bullish rejection candle",
                "No false breakout / immediate re-entry detected",
            ),
        )

    def _evaluate_bearish_breakout(
        self, context: StrategyContext, analysis: MarketAnalysis
    ) -> StrategyDecision | None:
        """Check for support breakout, retest hold, and bearish confirmation."""
        m15_ind = analysis.m15_indicators
        if len(m15_ind) < 5:
            return None

        current_close = float(m15_ind["close"].iloc[-1])
        current_open = float(m15_ind["open"].iloc[-1])
        atr_14 = float(m15_ind["atr_14"].iloc[-1])

        # Find broken support levels above current close
        supports = [
            z
            for z in analysis.sr_zones
            if z.level_type == "SUPPORT" and z.price_level > current_close
        ]
        if not supports:
            return None

        # Nearest broken support
        broken_sup = min(supports, key=lambda z: z.price_level)
        sup_level = broken_sup.price_level

        # Check breakout displacement in recent bars
        recent_bars = m15_ind.iloc[-10:]
        # Require a prior close above support so existing downtrend levels do not
        # masquerade as fresh breakdowns.
        prior_closes = m15_ind["close"].iloc[-20:-2]
        if prior_closes.empty or not bool((prior_closes > sup_level).any()):
            return None
        lowest_close = float(recent_bars["close"].min())
        displacement = sup_level - lowest_close
        if displacement < 0.4 * atr_14:
            return None

        # Check for False Breakout
        recent_closes = recent_bars["close"].tolist()
        for c in recent_closes[-3:-1]:
            if float(c) > sup_level + 0.2 * atr_14:
                return None

        # Check Retest
        recent_highs = [float(h) for h in recent_bars["high"].iloc[-4:]]
        retested = any(abs(h - sup_level) <= 0.5 * atr_14 for h in recent_highs)
        if not retested:
            return None

        # Check Volume
        if "tick_volume" in m15_ind.columns and m15_ind["tick_volume"].sum() > 0:
            avg_vol = float(m15_ind["tick_volume"].iloc[-20:].mean())
            max_recent_vol = float(recent_bars["tick_volume"].max())
            if max_recent_vol < avg_vol * 1.05:
                return None

        # Confirmation candle closed red holding below broken support
        if current_close > current_open or current_close > sup_level:
            return None

        # Target: Lower support or 1:2.5 R:R
        lower_sup = [
            z
            for z in analysis.sr_zones
            if z.level_type == "SUPPORT" and z.price_level < current_close
        ]
        target_sup = (
            max(lower_sup, key=lambda z: z.price_level).price_level
            if lower_sup
            else None
        )

        entry_exec = Decimal(str(context.bid))
        retest_swing_high = max(recent_highs)
        stop_loss = Decimal(str(round(retest_swing_high + 0.3 * atr_14, 5)))
        risk = stop_loss - entry_exec
        if risk <= Decimal("0"):
            return None

        if target_sup is not None and Decimal(str(target_sup)) < entry_exec:
            take_profit = Decimal(str(round(target_sup, 5)))
            rr = (entry_exec - take_profit) / risk
            if rr < Decimal("2.0"):
                take_profit = entry_exec - risk * max(
                    Decimal("2.0"), context.min_risk_reward
                )
                rr = (entry_exec - take_profit) / risk
        else:
            take_profit = entry_exec - risk * max(
                Decimal("2.0"), context.min_risk_reward
            )
            rr = (entry_exec - take_profit) / risk

        return StrategyDecision(
            decision="SELL",
            symbol=context.symbol,
            direction="SELL",
            reason=(
                f"Confirmed breakout below support {sup_level:.2f} "
                "with successful retest hold"
            ),
            entry_min=Decimal(str(context.bid)),
            entry_max=Decimal(str(context.ask)),
            stop_loss=round(stop_loss, 5),
            take_profit=round(take_profit, 5),
            risk_reward=round(rr, 2),
            strategy_name=self.name,
            market_regime=analysis.h1_regime.regime,
            detailed_reasons=(
                f"Support {sup_level:.2f} cleanly broken with ATR displacement",
                "Volume confirmed breakout strength",
                "Retest held with bearish rejection candle",
                "No false breakout / immediate re-entry detected",
            ),
        )

    @staticmethod
    def _no_trade(context: StrategyContext, reason: str) -> StrategyDecision:
        return StrategyDecision(
            decision="NO_TRADE",
            symbol=context.symbol,
            direction=None,
            reason=reason,
            strategy_name="BREAKOUT_RETEST",
        )
