"""Broker-aware position sizing accounting for spread, commission, and slippage."""

from decimal import ROUND_DOWN, Decimal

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
) -> tuple[Decimal, Decimal]:
    """Return volume and monetary risk using broker tick specifications."""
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

    effective_tick_value = specification.tick_value
    # Safety guard: for gold CFD / metals (XAUUSD) where contract size is 100 oz
    # and tick size is 0.01 USD, the tick value per 1.0 standard lot is
    # contract_size * tick_size (1.00 USD).
    if (
        specification.symbol.upper().startswith("XAU")
        and specification.contract_size > Decimal("0")
        and specification.tick_size > Decimal("0")
    ):
        standard_lot_tick_value = specification.contract_size * specification.tick_size
        if effective_tick_value < standard_lot_tick_value:
            effective_tick_value = standard_lot_tick_value

    effective_distance = (
        price_distance + max(Decimal("0"), slippage) + max(Decimal("0"), spread)
    )
    loss_per_lot = (
        effective_distance / specification.tick_size * effective_tick_value
    ) + max(Decimal("0"), commission_per_lot)
    if loss_per_lot <= 0:
        raise ValueError("loss per lot must be positive")

    raw_volume = monetary_budget / loss_per_lot
    volume = (raw_volume / specification.volume_step).to_integral_value(
        rounding=ROUND_DOWN
    ) * specification.volume_step
    if volume < specification.volume_min:
        raise ValueError("calculated volume is below broker minimum")
    volume = min(volume, specification.volume_max)
    actual_risk = volume * loss_per_lot
    return volume, actual_risk
