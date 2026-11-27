"""Final deterministic risk gate."""

from decimal import Decimal

from app.risk.position_sizing import calculate_position_size
from app.risk.types import RiskAssessment, RiskContext
from app.risk.validators import (
    calculate_risk_reward,
    validate_stop_loss,
    validate_take_profit,
)


class RiskEngine:
    """Reject any setup that violates a configured risk rule."""

    def assess(self, context: RiskContext) -> RiskAssessment:
        """Return a fail-closed assessment without invoking external providers."""
        reasons: list[str] = []
        if context.direction not in {"BUY", "SELL"}:
            reasons.append("invalid direction")
        if context.account_equity <= 0:
            reasons.append("invalid account equity")
        if context.risk_per_trade <= 0:
            reasons.append("risk per trade must be positive")
        if context.risk_per_trade > context.max_risk_per_trade:
            reasons.append("risk per trade exceeds configured maximum")
        if context.simultaneous_trades >= context.max_simultaneous_trades:
            reasons.append("maximum simultaneous trades reached")
        if context.daily_drawdown >= context.max_daily_drawdown:
            reasons.append("daily drawdown limit reached")
        if context.spread > context.max_spread:
            reasons.append("spread exceeds configured maximum")
        if context.prices_are_stale:
            reasons.append("prices are stale")
        if not context.volatility_valid:
            reasons.append("market volatility exceeds safety threshold")
        if context.news_blackout:
            reasons.append("news blackout period active")
        if context.cooldown_active:
            reasons.append("risk cooldown active after prior rejection")
        if context.consecutive_losses >= context.max_consecutive_losses:
            reasons.append("maximum consecutive loss limit reached")
        if (
            context.daily_risk_allocated + context.risk_per_trade
            > context.max_daily_risk_budget
        ):
            reasons.append("maximum daily risk budget exceeded")

        stop_reason = validate_stop_loss(
            context.direction, context.entry_price, context.stop_loss
        )
        if context.sl_required and stop_reason:
            reasons.append(stop_reason)
        take_profit_reason = validate_take_profit(
            context.direction, context.entry_price, context.take_profit
        )
        if context.tp_required and take_profit_reason:
            reasons.append(take_profit_reason)

        risk_reward = None
        if not stop_reason and not take_profit_reason:
            assert context.stop_loss is not None
            assert context.take_profit is not None
            try:
                risk_reward = calculate_risk_reward(
                    context.entry_price, context.stop_loss, context.take_profit
                )
            except ValueError as exc:
                reasons.append(str(exc))
            else:
                if risk_reward < context.min_risk_reward:
                    reasons.append("risk/reward is below configured minimum")

        if reasons:
            return RiskAssessment(
                accepted=False,
                reasons=tuple(reasons),
                position_size=None,
                monetary_risk=None,
                risk_reward=risk_reward,
                status="REJECTED",
            )

        assert context.stop_loss is not None
        try:
            volume, monetary_risk = calculate_position_size(
                account_equity=context.account_equity,
                risk_per_trade=context.risk_per_trade,
                entry_price=context.entry_price,
                stop_loss=context.stop_loss,
                specification=context.symbol_specification,
                commission_per_lot=context.commission_per_lot,
                slippage=context.slippage,
                spread=(
                    context.spread if context.include_spread_in_sizing else Decimal("0")
                ),
            )
        except (ValueError, ArithmeticError) as exc:
            return RiskAssessment(
                accepted=False,
                reasons=(str(exc),),
                position_size=None,
                monetary_risk=None,
                risk_reward=risk_reward,
                status="REJECTED",
            )
        return RiskAssessment(
            accepted=True,
            reasons=(),
            position_size=volume,
            monetary_risk=monetary_risk,
            risk_reward=risk_reward,
            status="APPROVED",
        )
