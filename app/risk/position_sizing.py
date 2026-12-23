"""Broker-aware position sizing accounting for spread, commission, and slippage."""

from decimal import ROUND_CEILING, ROUND_DOWN, Decimal
from fractions import Fraction
from math import lcm

from app.market_data.types import SymbolSpecification


def calculate_position_size(
    account_equity: Decimal,
    risk_per_trade: Decimal,
    entry_price: Decimal,
    stop_loss: Decimal,
    specification: SymbolSpecification,
    *,
    commission_per_lot: Decimal = Decimal("0"),
    slippage: Decimal = Decimal("0"),
    spread: Decimal = Decimal("0"),
    currency_digits: int = 2,
    allocations: tuple[Decimal, ...] = (),
) -> tuple[Decimal, Decimal]:
    """Return volume and monetary risk using broker tick specifications."""
    values = (
        account_equity,
        risk_per_trade,
        entry_price,
        stop_loss,
        specification.tick_size,
        specification.tick_value,
        specification.volume_min,
        specification.volume_max,
        specification.volume_step,
        specification.contract_size,
        commission_per_lot,
        slippage,
        spread,
    )
    if any(not value.is_finite() for value in values):
        raise ValueError("non-finite sizing input")
    if min(entry_price, stop_loss, specification.contract_size) <= 0:
        raise ValueError("price and contract size must be positive")
    if min(commission_per_lot, slippage, spread) < 0 or not 0 <= currency_digits <= 8:
        raise ValueError("invalid cost or currency precision")
    monetary_budget = account_equity * risk_per_trade
    price_distance = abs(entry_price - stop_loss)
    if monetary_budget <= 0 or price_distance <= 0:
        raise ValueError("equity, risk, and stop distance must be positive")
    if specification.tick_size <= 0 or specification.tick_value <= 0:
        raise ValueError("broker tick size and value must be positive")
    if (
        specification.volume_min <= 0
        or specification.volume_max < specification.volume_min
        or specification.volume_step <= 0
    ):
        raise ValueError("broker volume limits and step must be valid")

    effective_tick_value = (
        specification.tick_value_loss
        if specification.tick_value_loss is not None
        else specification.tick_value
    )
    if not effective_tick_value.is_finite() or effective_tick_value <= 0:
        raise ValueError("broker loss tick value must be positive and finite")

    profit_tick = (
        specification.tick_value_profit
        if specification.tick_value_profit is not None
        else specification.tick_value
    )
    if not profit_tick.is_finite() or profit_tick <= 0:
        raise ValueError("broker profit tick value must be positive and finite")
    loss_per_lot = (
        price_distance * effective_tick_value
        + (slippage * 2 + spread) * max(effective_tick_value, profit_tick)
    ) / specification.tick_size + commission_per_lot
    if loss_per_lot <= 0:
        raise ValueError("loss per lot must be positive")

    quantum = Decimal(1).scaleb(-currency_digits)
    budget = monetary_budget.quantize(quantum, rounding=ROUND_DOWN)
    maximum = specification.volume_max
    if specification.volume_limit is not None:
        limit = specification.volume_limit
        if not limit.is_finite() or limit < 0:
            raise ValueError("invalid broker aggregate volume limit")
        if limit > 0:
            maximum = min(maximum, limit)
    raw_volume = min(budget / loss_per_lot, maximum)
    volume = (raw_volume / specification.volume_step).to_integral_value(
        rounding=ROUND_DOWN
    ) * specification.volume_step
    if allocations:
        if (
            any(not a.is_finite() or a < 0 for a in allocations)
            or sum(allocations) != 1
        ):
            raise ValueError("invalid target volume allocations")
        # Identical percentages on the lot grid, not arbitrary rounding of each exit.
        multiple = lcm(*(Fraction(a).denominator for a in allocations if a > 0))
        lots_step = specification.volume_step * multiple
        volume = (volume / lots_step).to_integral_value(rounding=ROUND_DOWN) * lots_step
        if any(volume * a < specification.volume_min for a in allocations if a > 0):
            raise ValueError("budget cannot fund exact minimum-lot partial exits")
    if volume < specification.volume_min:
        raise ValueError("calculated volume is below broker minimum")
    actual_risk = (volume * loss_per_lot).quantize(quantum, rounding=ROUND_CEILING)
    if actual_risk > monetary_budget:
        raise ValueError("rounded monetary risk exceeds budget")
    return volume, actual_risk
