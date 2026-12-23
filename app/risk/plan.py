"""Versioned risk metrics for the same price-touch plan used by simulation."""

from dataclasses import dataclass
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

ZERO = Decimal("0")
ONE = Decimal("1")
VERSION = "risk-plan-v4"


@dataclass(frozen=True, slots=True)
class PlanRisk:
    final_rr: Decimal
    gross_weighted_r: Decimal
    net_weighted_r: Decimal
    net_weighted_rr: Decimal
    full_stop_net_r: Decimal
    partial_then_stop_net_r: tuple[Decimal, ...]


def round_price(price: Decimal, tick_size: Decimal, *, up: bool) -> Decimal:
    if not price.is_finite() or not tick_size.is_finite() or min(price, tick_size) <= 0:
        raise ValueError("invalid price or tick grid")
    return (price / tick_size).to_integral_value(
        rounding=ROUND_CEILING if up else ROUND_FLOOR
    ) * tick_size


def plan_risk(
    *,
    direction: str,
    entry: Decimal,
    stop: Decimal,
    targets: tuple[Decimal | None, ...],
    allocations: tuple[Decimal, ...],
    slippage: Decimal,
    commission_r: Decimal,
    breakeven_mode: str,
    reward_to_loss_tick_ratio: Decimal = ONE,
) -> PlanRisk:
    if direction not in {"BUY", "SELL"} or breakeven_mode not in {"TP1", "TP2", "NONE"}:
        raise ValueError("invalid direction or breakeven mode")
    if len(targets) != len(allocations) or not targets or len(targets) > 3:
        raise ValueError("invalid targets and allocations")
    if any(not x.is_finite() or x <= ZERO for x in (entry, stop)):
        raise ValueError("invalid entry or stop price")
    if not reward_to_loss_tick_ratio.is_finite() or reward_to_loss_tick_ratio <= ZERO:
        raise ValueError("invalid directional tick-value ratio")
    if any(
        not x.is_finite() or x < ZERO for x in (*allocations, slippage, commission_r)
    ):
        raise ValueError("negative or non-finite allocation/cost")
    if sum(allocations) != ONE:
        raise ValueError("target allocations must total one")
    sign = ONE if direction == "BUY" else -ONE
    distance = (entry - stop) * sign
    if distance <= ZERO:
        raise ValueError("stop on wrong side")
    last = ZERO
    gross = ZERO
    remaining = ONE
    partials = []
    gap = False
    fee = slippage * 2 / distance * max(ONE, reward_to_loss_tick_ratio) + commission_r
    for i, (target, allocation) in enumerate(zip(targets, allocations, strict=True), 1):
        if target is None:
            gap = True
            if allocation != ZERO:
                raise ValueError("absent target has allocation")
            continue
        if gap or not target.is_finite() or target <= ZERO or allocation <= ZERO:
            raise ValueError("invalid target or allocation")
        rr = (target - entry) * sign / distance
        if rr <= last:
            raise ValueError("targets must be strictly ordered")
        last = rr
        gross += allocation * rr * reward_to_loss_tick_ratio
        remaining -= allocation
        if remaining > ZERO:
            be = breakeven_mode == "TP1" or (breakeven_mode == "TP2" and i >= 2)
            partials.append(gross - (ZERO if be else remaining) - fee)
    if last <= ZERO or remaining != ZERO:
        raise ValueError("incomplete target plan")
    net = gross - fee
    return PlanRisk(last, gross, net, net / (ONE + fee), -ONE - fee, tuple(partials))
