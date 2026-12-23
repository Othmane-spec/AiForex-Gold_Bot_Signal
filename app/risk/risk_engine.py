"""Deterministic, fail-closed risk gate. No execution or external side effects."""

from decimal import ROUND_CEILING, Decimal

from app.risk.plan import PlanRisk, plan_risk
from app.risk.position_sizing import calculate_position_size
from app.risk.types import RiskAssessment, RiskContext
from app.risk.validators import (
    calculate_risk_reward,
    validate_stop_loss,
    validate_take_profit,
)


class RiskEngine:
    """Separate final-target R, weighted plan R and the broker sizing estimate."""

    def assess(self, context: RiskContext) -> RiskAssessment:
        reasons = list(context.portfolio_reasons)
        plan: PlanRisk | None = None
        rr: Decimal | None = None
        margin: Decimal | None = None
        broker_loss: Decimal | None = None

        def reject() -> RiskAssessment:
            return RiskAssessment(
                False,
                tuple(dict.fromkeys(reasons)),
                None,
                None,
                rr,
                "REJECTED",
                plan,
                context.rr_basis,
                margin,
                broker_loss,
                context.account_currency,
            )

        decimals = (
            context.entry_price,
            context.account_equity,
            context.risk_per_trade,
            context.max_risk_per_trade,
            context.min_risk_reward,
            context.daily_drawdown,
            context.max_daily_drawdown,
            context.spread,
            context.max_spread,
            context.daily_risk_allocated,
            context.max_daily_risk_budget,
            context.commission_per_lot,
            context.slippage,
        )
        if any(not x.is_finite() for x in decimals) or any(
            x is not None and not x.is_finite()
            for x in (context.stop_loss, context.take_profit)
        ):
            reasons.append("non-finite risk input")
            return reject()
        if context.direction not in {"BUY", "SELL"}:
            reasons.append("invalid direction")
        if context.entry_price <= 0 or any(
            x is not None and x <= 0 for x in (context.stop_loss, context.take_profit)
        ):
            reasons.append("prices must be positive")
        if context.account_equity <= 0:
            reasons.append("invalid account equity")
        if context.risk_per_trade <= 0:
            reasons.append("risk per trade must be positive")
        if context.risk_per_trade > context.max_risk_per_trade:
            reasons.append("risk per trade exceeds configured maximum")
        if (
            not 0 < context.max_risk_per_trade <= 1
            or not 0 < context.max_daily_drawdown <= 1
            or not 0 < context.max_daily_risk_budget <= 1
            or context.min_risk_reward <= 0
            or context.max_spread <= 0
            or min(
                context.spread,
                context.daily_drawdown,
                context.daily_risk_allocated,
                context.commission_per_lot,
                context.slippage,
            )
            < 0
            or min(context.simultaneous_trades, context.consecutive_losses) < 0
            or min(context.max_simultaneous_trades, context.max_consecutive_losses) <= 0
        ):
            reasons.append("invalid risk limit or negative input")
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
        if (
            context.cooldown_active
            or context.consecutive_losses >= context.max_consecutive_losses
        ):
            reasons.append("risk cooldown active after loss limit")
        if (
            context.daily_risk_allocated + context.risk_per_trade
            > context.max_daily_risk_budget
        ):
            reasons.append("maximum daily risk budget exceeded")
        if context.rr_basis not in {"FINAL_TARGET", "NET_WEIGHTED"}:
            reasons.append("invalid RR policy")

        stop_reason = validate_stop_loss(
            context.direction, context.entry_price, context.stop_loss
        )
        tp_reason = validate_take_profit(
            context.direction, context.entry_price, context.take_profit
        )
        # SL and TP are always mandatory for sized plans.
        if stop_reason:
            reasons.append(stop_reason)
        if tp_reason:
            reasons.append(tp_reason)
        spec = context.symbol_specification
        if (
            not spec.tick_size.is_finite()
            or spec.tick_size <= 0
            or not spec.tick_value.is_finite()
            or spec.tick_value <= 0
        ):
            reasons.append("broker tick size and value must be positive")
        if context.require_broker_checks:
            if context.rr_basis != "NET_WEIGHTED":
                reasons.append("live signal policy requires net weighted RR")
            if spec.stops_level_points is None or spec.stops_level_points < 0:
                reasons.append("broker minimum stop distance unavailable")
            if context.broker_estimate is None or context.margin_free is None:
                reasons.append("broker margin or stop-loss estimate unavailable")
            if spec.tick_value_loss is None or spec.tick_value_profit is None:
                reasons.append("broker directional tick values unavailable")
            if (
                spec.symbol.upper().startswith("XAUUSD")
                and spec.currency_profit == context.account_currency == "USD"
                and spec.tick_value_loss is not None
            ):
                theoretical = spec.contract_size * spec.tick_size
                if (
                    not theoretical.is_finite()
                    or theoretical <= 0
                    or not spec.tick_value_loss.is_finite()
                    or abs(spec.tick_value_loss - theoretical)
                    > theoretical * Decimal("0.01")
                ):
                    reasons.append(
                        "USD gold tick value differs from contract calculation"
                    )
        if context.entry_min is not None or context.entry_max is not None:
            lo, hi = context.entry_min, context.entry_max
            if (
                lo is None
                or hi is None
                or not lo.is_finite()
                or not hi.is_finite()
                or lo <= 0
                or hi < lo
            ):
                reasons.append("invalid entry zone")
            else:
                expected = hi if context.direction == "BUY" else lo
                if expected != context.entry_price:
                    reasons.append("risk entry is not conservative entry-zone endpoint")
                if (
                    spec.tick_size.is_finite()
                    and spec.tick_size > 0
                    and (lo % spec.tick_size or hi % spec.tick_size)
                ):
                    reasons.append("entry zone outside tick grid")
                closest_stop_entry = lo if context.direction == "BUY" else hi
                if validate_stop_loss(
                    context.direction, closest_stop_entry, context.stop_loss
                ):
                    reasons.append("stop intersects entry zone")
                if (
                    context.stop_loss is not None
                    and spec.stops_level_points is not None
                    and spec.point.is_finite()
                    and abs(closest_stop_entry - context.stop_loss)
                    < spec.point * spec.stops_level_points
                ):
                    reasons.append(
                        "broker minimum distance violated at entry-zone edge"
                    )
        if context.margin_free is not None and (
            not context.margin_free.is_finite() or context.margin_free <= 0
        ):
            reasons.append("no available margin")
        if not context.account_currency or not 0 <= context.currency_digits <= 8:
            reasons.append("invalid account monetary units")

        if (
            not stop_reason
            and not tp_reason
            and not any(
                x is not None and x <= 0
                for x in (context.stop_loss, context.take_profit)
            )
        ):
            assert context.stop_loss is not None and context.take_profit is not None
            try:
                rr = calculate_risk_reward(
                    context.entry_price, context.stop_loss, context.take_profit
                )
                if spec.tick_size.is_finite() and spec.tick_size > 0:
                    levels = (
                        context.entry_price,
                        context.stop_loss,
                        context.take_profit,
                        *(t for t in context.targets if t is not None),
                    )
                    if any(not t.is_finite() or t % spec.tick_size for t in levels):
                        reasons.append("price outside broker tick grid")
                    if spec.stops_level_points is not None:
                        distance = spec.point * spec.stops_level_points
                        if (
                            not distance.is_finite()
                            or distance < 0
                            or any(
                                abs(t - context.entry_price) < distance
                                for t in levels[1:]
                            )
                        ):
                            reasons.append("broker minimum stop distance violated")
                if context.targets or context.rr_basis == "NET_WEIGHTED":
                    targets = context.targets or (context.take_profit,)
                    allocations = context.allocations or (Decimal("1"),)
                    if context.take_profit != next(
                        (t for t in reversed(targets) if t is not None), None
                    ):
                        raise ValueError("final target differs from exit plan")
                    tick_profit = (
                        spec.tick_value_profit
                        if spec.tick_value_profit is not None
                        else spec.tick_value
                    )
                    tick_loss = (
                        spec.tick_value_loss
                        if spec.tick_value_loss is not None
                        else spec.tick_value
                    )
                    if any(
                        not x.is_finite() or x <= 0
                        for x in (tick_profit, tick_loss, spec.tick_size)
                    ):
                        raise ValueError("invalid directional tick values")
                    stop_distance = abs(context.entry_price - context.stop_loss)
                    commission_r = context.commission_per_lot / (
                        stop_distance / spec.tick_size * tick_loss
                    )
                    plan = plan_risk(
                        direction=context.direction,
                        entry=context.entry_price,
                        stop=context.stop_loss,
                        targets=targets,
                        allocations=allocations,
                        slippage=context.slippage,
                        commission_r=commission_r,
                        breakeven_mode=context.breakeven_mode,
                        reward_to_loss_tick_ratio=tick_profit / tick_loss,
                    )
                    if plan.net_weighted_r <= 0:
                        reasons.append(
                            "weighted plan has non-positive estimated net reward"
                        )
                if context.rr_basis == "NET_WEIGHTED":
                    if plan is None or plan.net_weighted_rr < context.min_risk_reward:
                        reasons.append(
                            "net weighted risk/reward is below configured minimum"
                        )
                elif rr < context.min_risk_reward:
                    reasons.append("risk/reward is below configured minimum")
            except (ValueError, ArithmeticError) as exc:
                reasons.append(str(exc))
        if reasons:
            return reject()

        assert context.stop_loss is not None
        try:
            volume, monetary_risk = calculate_position_size(
                account_equity=context.account_equity,
                risk_per_trade=context.risk_per_trade,
                entry_price=context.entry_price,
                stop_loss=context.stop_loss,
                specification=spec,
                commission_per_lot=context.commission_per_lot,
                slippage=context.slippage,
                spread=context.spread
                if context.include_spread_in_sizing
                else Decimal("0"),
                currency_digits=context.currency_digits,
                allocations=context.allocations
                if context.require_broker_checks
                else (),
            )
            if context.broker_estimate is not None:
                broker_loss, margin = context.broker_estimate(
                    context.direction, volume, context.entry_price, context.stop_loss
                )
                if (
                    not broker_loss.is_finite()
                    or not margin.is_finite()
                    or broker_loss <= 0
                    or margin < 0
                ):
                    raise ValueError("invalid broker monetary estimate")
                tick_loss = (
                    spec.tick_value_loss
                    if spec.tick_value_loss is not None
                    else spec.tick_value
                )
                internal_stop = (
                    abs(context.entry_price - context.stop_loss)
                    / spec.tick_size
                    * tick_loss
                    * volume
                )
                minor = Decimal(1).scaleb(-context.currency_digits)
                if abs(internal_stop - broker_loss) > max(
                    minor, internal_stop * Decimal("0.01")
                ):
                    raise ValueError("broker and internal stop-loss estimates disagree")
                monetary_risk = (
                    monetary_risk + max(Decimal("0"), broker_loss - internal_stop)
                ).quantize(minor, rounding=ROUND_CEILING)
                if monetary_risk > context.account_equity * context.risk_per_trade:
                    raise ValueError("broker-adjusted risk exceeds monetary budget")
                if context.margin_free is None or margin >= context.margin_free:
                    raise ValueError("insufficient free margin")
        except (
            ValueError,
            ArithmeticError,
            RuntimeError,
            AttributeError,
            TypeError,
        ) as exc:
            reasons.append(str(exc))
            return reject()
        return RiskAssessment(
            True,
            (),
            volume,
            monetary_risk,
            rr,
            "APPROVED",
            plan,
            context.rr_basis,
            margin,
            broker_loss,
            context.account_currency,
        )
