"""Deterministic outcome labeling."""

from decimal import Decimal

from app.learning.types import ClosedTrade, LabeledTrade


def label_trade(trade: ClosedTrade, break_even_tolerance: Decimal) -> LabeledTrade:
    """Label one closed trade without using future or training information."""
    if break_even_tolerance < 0:
        raise ValueError("break-even tolerance cannot be negative")
    if abs(trade.pnl) <= break_even_tolerance:
        label = "BREAK EVEN"
    elif trade.pnl > 0:
        label = "WIN"
    else:
        label = "LOSS"
    return LabeledTrade(
        closed_at=trade.closed_at,
        label=label,
        r_multiple=trade.r_multiple,
        features=dict(trade.features),
    )
