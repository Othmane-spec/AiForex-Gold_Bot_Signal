"""Strategy 3: Liquidity Sweep + Market Structure Shift (MSS)."""

from decimal import Decimal

from app.analysis.smc_detector import (
    detect_liquidity_sweep,
    detect_market_structure_shift,
)
from app.analysis.ta_engine import MarketAnalysis
from app.strategies.base_strategy import StrategyContext, StrategyDecision


class LiquiditySweepMSSStrategy:
    """Identify liquidity sweeps, directional displacement, and MSS reversals."""

    name = "LIQUIDITY_SWEEP_MSS"
    version = "1.0.0"

    def evaluate(self, context: StrategyContext) -> StrategyDecision:
        """Evaluate deterministic rules for Liquidity Sweep + MSS."""
        analysis: MarketAnalysis | None = context.market_analysis
        if analysis is None:
            return self._no_trade(context, "market analysis unavailable")

        # 1. Evaluate Bullish Setup (Swept Lows -> Bullish MSS)
        buy_setup = self._evaluate_bullish(context, analysis)
        if buy_setup is not None:
            return buy_setup

        # 2. Evaluate Bearish Setup (Swept Highs -> Bearish MSS)
        sell_setup = self._evaluate_bearish(context, analysis)
        if sell_setup is not None:
            return sell_setup

        return self._no_trade(
            context, "no confirmed liquidity sweep and MSS reversal pattern"
        )

    def _evaluate_bullish(
        self, context: StrategyContext, analysis: MarketAnalysis
    ) -> StrategyDecision | None:
        """Check for Bullish Liquidity Sweep + MSS + FVG entry."""
        m15_ind = analysis.m15_indicators
        if len(m15_ind) < 10:
            return None

        atr_14 = float(m15_ind["atr_14"].iloc[-1])

        # 1. Collect low liquidity levels (swing lows + EQL pools + S/R support)
        levels_to_sweep: list[float] = []
        if analysis.m15_structure.swing_low is not None:
            levels_to_sweep.append(analysis.m15_structure.swing_low)
        for pool in analysis.liquidity_pools:
            if pool.level_type == "EQL":
                levels_to_sweep.append(pool.price)
        for zone in analysis.sr_zones:
            if zone.level_type == "SUPPORT":
                levels_to_sweep.append(zone.price_level)

        if not levels_to_sweep:
            return None

        # 2. Detect Bullish Liquidity Sweep in recent bars
        sweep = detect_liquidity_sweep(
            m15_ind, levels=levels_to_sweep, atr_value=atr_14, lookback_bars=8
        )
        if sweep is None or sweep.sweep_type != "BULLISH":
            return None

        # 3. Detect Displacement & Bullish MSS
        mss = detect_market_structure_shift(m15_ind, sweep=sweep)
        if mss is None or mss.shift_type != "BULLISH":
            return None

        # 4. Check Bullish FVG mitigation / entry zone retracement
        current_close = float(m15_ind["close"].iloc[-1])
        bullish_fvgs = [
            fvg
            for fvg in analysis.fair_value_gaps
            if fvg.fvg_type == "BULLISH" and not fvg.is_mitigated
        ]
        fvg_entry = False
        if bullish_fvgs:
            # Check if current close is inside or immediately above the unmitigated FVG
            latest_fvg = bullish_fvgs[-1]
            if latest_fvg.bottom <= current_close <= latest_fvg.top + 0.3 * atr_14:
                fvg_entry = True

        # If no FVG, require retracement into upper half of sweep range
        if not fvg_entry and current_close < sweep.level_swept:
            return None

        # 5. Define SL beyond sweep extreme with ATR buffer
        # All arithmetic uses Decimal to avoid float/Decimal TypeError
        entry_exec = Decimal(str(context.ask))
        d_atr = Decimal(str(atr_14))
        d_sweep_extreme = Decimal(str(sweep.sweep_extreme))
        stop_loss = round(d_sweep_extreme - Decimal("0.25") * d_atr, 5)
        risk = entry_exec - stop_loss
        if risk <= Decimal("0"):
            return None

        # 6. Target opposing liquidity (swing high or 1:2.5 R:R)
        opposing_high = analysis.m15_structure.swing_high
        if opposing_high is not None and Decimal(str(opposing_high)) > entry_exec:
            take_profit = Decimal(str(round(opposing_high, 5)))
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
                f"Bullish sweep of {sweep.level_swept:.2f} confirmed with "
                f"MSS breaking {mss.broken_level:.2f}"
            ),
            entry_min=Decimal(str(context.bid)),
            entry_max=Decimal(str(context.ask)),
            stop_loss=round(stop_loss, 5),
            take_profit=round(take_profit, 5),
            risk_reward=round(rr, 2),
            strategy_name=self.name,
            market_regime=analysis.m15_regime.regime,
            detailed_reasons=(
                f"Sell-side liquidity swept at {sweep.level_swept:.2f} "
                f"(Extreme: {sweep.sweep_extreme:.2f})",
                "Bullish displacement confirmed",
                f"Market Structure Shift confirmed above {mss.broken_level:.2f}",
                "Price retraced into bullish entry zone / FVG",
            ),
        )

    def _evaluate_bearish(
        self, context: StrategyContext, analysis: MarketAnalysis
    ) -> StrategyDecision | None:
        """Check for Bearish Liquidity Sweep + MSS + FVG entry."""
        m15_ind = analysis.m15_indicators
        if len(m15_ind) < 10:
            return None

        atr_14 = float(m15_ind["atr_14"].iloc[-1])

        # 1. Collect high liquidity levels (swing highs + EQH pools + S/R resistance)
        levels_to_sweep: list[float] = []
        if analysis.m15_structure.swing_high is not None:
            levels_to_sweep.append(analysis.m15_structure.swing_high)
        for pool in analysis.liquidity_pools:
            if pool.level_type == "EQH":
                levels_to_sweep.append(pool.price)
        for zone in analysis.sr_zones:
            if zone.level_type == "RESISTANCE":
                levels_to_sweep.append(zone.price_level)

        if not levels_to_sweep:
            return None

        # 2. Detect Bearish Liquidity Sweep
        sweep = detect_liquidity_sweep(
            m15_ind, levels=levels_to_sweep, atr_value=atr_14, lookback_bars=8
        )
        if sweep is None or sweep.sweep_type != "BEARISH":
            return None

        # 3. Detect Bearish MSS
        mss = detect_market_structure_shift(m15_ind, sweep=sweep)
        if mss is None or mss.shift_type != "BEARISH":
            return None

        # 4. Check Bearish FVG / retracement entry
        current_close = float(m15_ind["close"].iloc[-1])
        bearish_fvgs = [
            fvg
            for fvg in analysis.fair_value_gaps
            if fvg.fvg_type == "BEARISH" and not fvg.is_mitigated
        ]
        fvg_entry = False
        if bearish_fvgs:
            latest_fvg = bearish_fvgs[-1]
            if latest_fvg.bottom - 0.3 * atr_14 <= current_close <= latest_fvg.top:
                fvg_entry = True

        if not fvg_entry and current_close > sweep.level_swept:
            return None

        # 5. Define SL beyond sweep extreme
        # All arithmetic uses Decimal to avoid float/Decimal TypeError
        entry_exec = Decimal(str(context.bid))
        d_atr = Decimal(str(atr_14))
        d_sweep_extreme = Decimal(str(sweep.sweep_extreme))
        stop_loss = round(d_sweep_extreme + Decimal("0.25") * d_atr, 5)
        risk = stop_loss - entry_exec
        if risk <= Decimal("0"):
            return None

        # 6. Target opposing liquidity
        opposing_low = analysis.m15_structure.swing_low
        if opposing_low is not None and Decimal(str(opposing_low)) < entry_exec:
            take_profit = Decimal(str(round(opposing_low, 5)))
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
                f"Bearish sweep of {sweep.level_swept:.2f} confirmed with "
                f"MSS breaking {mss.broken_level:.2f}"
            ),
            entry_min=Decimal(str(context.bid)),
            entry_max=Decimal(str(context.ask)),
            stop_loss=round(stop_loss, 5),
            take_profit=round(take_profit, 5),
            risk_reward=round(rr, 2),
            strategy_name=self.name,
            market_regime=analysis.m15_regime.regime,
            detailed_reasons=(
                f"Buy-side liquidity swept at {sweep.level_swept:.2f} "
                f"(Extreme: {sweep.sweep_extreme:.2f})",
                "Bearish displacement confirmed",
                f"Market Structure Shift confirmed below {mss.broken_level:.2f}",
                "Price retraced into bearish entry zone / FVG",
            ),
        )

    @staticmethod
    def _no_trade(context: StrategyContext, reason: str) -> StrategyDecision:
        return StrategyDecision(
            decision="NO_TRADE",
            symbol=context.symbol,
            direction=None,
            reason=reason,
            strategy_name="LIQUIDITY_SWEEP_MSS",
        )
