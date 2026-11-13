"""Independent risk rule validators."""

from decimal import Decimal


def validate_stop_loss(
    direction: str, entry_price: Decimal, stop_loss: Decimal | None
) -> str | None:
    """Return a rejection reason for an invalid stop loss."""
    if stop_loss is None:
        return "missing stop loss"
    if direction == "BUY" and stop_loss >= entry_price:
        return "BUY stop loss must be below entry"
    if direction == "SELL" and stop_loss <= entry_price:
        return "SELL stop loss must be above entry"
    return None


def validate_take_profit(
    direction: str, entry_price: Decimal, take_profit: Decimal | None
) -> str | None:
    """Return a rejection reason for an invalid take profit."""
    if take_profit is None:
        return "missing take profit"
    if direction == "BUY" and take_profit <= entry_price:
        return "BUY take profit must be above entry"
    if direction == "SELL" and take_profit >= entry_price:
        return "SELL take profit must be below entry"
    return None


def calculate_risk_reward(
    entry_price: Decimal,
    stop_loss: Decimal,
    take_profit: Decimal,
) -> Decimal:
    """Calculate absolute reward divided by absolute risk."""
    risk = abs(entry_price - stop_loss)
    if risk <= 0:
        raise ValueError("stop distance must be positive")
    return abs(take_profit - entry_price) / risk
