"""Trend-following and market-structure pullback strategy."""

from decimal import Decimal

from app.strategies.base_strategy import StrategyContext, StrategyDecision


class TrendPullbackStrategy:
    """Initial deterministic H1 trend and M15 pullback strategy."""

    name = "trend_pullback"
    version = "1.0.0"

    def evaluate(self, context: StrategyContext) -> StrategyDecision:
        """Return a BUY, SELL, or fail-closed NO_TRADE decision."""
        no_trade = self._precondition_failure(context)
        if no_trade is not None:
            return no_trade

        if self._is_buy(context):
            return self._build_decision(context, "BUY")
        if self._is_sell(context):
            return self._build_decision(context, "SELL")
        return self._no_trade(context, "timeframes or confirmation conflict")

    def _precondition_failure(
        self, context: StrategyContext
    ) -> StrategyDecision | None:
        checks = (
            (context.timeframe != "M15", "unsupported strategy timeframe"),
            (context.news_status != "CLEAR", "news window is blocked or unavailable"),
            (context.duplicate_setup, "duplicate setup"),
            (context.spread > context.max_spread, "excessive spread"),
            (context.spread < Decimal("0"), "invalid spread"),
            (context.max_spread < Decimal("0"), "invalid maximum spread"),
            (context.atr <= Decimal("0"), "invalid ATR"),
            (context.min_risk_reward <= Decimal("0"), "invalid minimum risk/reward"),
            (context.m15_close <= Decimal("0"), "invalid market close"),
            (
                context.bid <= Decimal("0") or context.ask <= Decimal("0"),
                "invalid price",
            ),
            (context.ask < context.bid, "ask below bid"),
        )
        for failed, reason in checks:
            if failed:
                return self._no_trade(context, reason)
        return None

    @staticmethod
    def _is_buy(context: StrategyContext) -> bool:
        """Check the complete bullish setup."""
        return (
            context.h1_structure.trend == "BULLISH"
            and context.m15_structure.trend == "BULLISH"
            and context.m15_pullback
            and context.bullish_confirmation
        )

    @staticmethod
    def _is_sell(context: StrategyContext) -> bool:
        """Check the complete bearish setup."""
        return (
            context.h1_structure.trend == "BEARISH"
            and context.m15_structure.trend == "BEARISH"
            and context.m15_pullback
            and context.bearish_confirmation
        )

    def _build_decision(
        self, context: StrategyContext, direction: str
    ) -> StrategyDecision:
        """Build levels from confirmed M15 structure and the current quote."""
        structure_level = (
            context.m15_structure.swing_low
            if direction == "BUY"
            else context.m15_structure.swing_high
        )
        if structure_level is None:
            return self._no_trade(context, "missing structural stop level")

        entry_min = context.bid
        entry_max = context.ask
        # Market BUY fills at Ask; market SELL fills at Bid
        entry_exec = context.ask if direction == "BUY" else context.bid
        stop_loss = Decimal(str(structure_level))
        risk = abs(entry_exec - stop_loss)
        if risk <= Decimal("0"):
            return self._no_trade(context, "invalid stop loss distance")

        take_profit = (
            entry_exec + risk * context.min_risk_reward
            if direction == "BUY"
            else entry_exec - risk * context.min_risk_reward
        )
        if direction == "BUY" and stop_loss >= entry_exec:
            return self._no_trade(context, "BUY stop loss is not below entry")
        if direction == "SELL" and stop_loss <= entry_exec:
            return self._no_trade(context, "SELL stop loss is not above entry")
        return StrategyDecision(
            decision=direction,
            symbol=context.symbol,
            direction=direction,
            reason="trend, structure, pullback, and confirmation aligned",
            entry_min=entry_min,
            entry_max=entry_max,
            stop_loss=stop_loss,
            take_profit=take_profit,
            risk_reward=context.min_risk_reward,
        )

    @staticmethod
    def _no_trade(context: StrategyContext, reason: str) -> StrategyDecision:
        """Create an explicit no-trade result."""
        return StrategyDecision(
            decision="NO_TRADE",
            symbol=context.symbol,
            direction=None,
            reason=reason,
        )
