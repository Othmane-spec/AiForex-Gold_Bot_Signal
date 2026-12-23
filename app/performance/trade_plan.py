"""Versioned simulation plan. Legacy plans need an explicit replay scenario."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from app.database.models.entities import Signal
from app.performance.outcome_engine import (
    VERSION,
    OutcomeSignal,
    SimulationCosts,
    validate_plan,
)


@dataclass(frozen=True, slots=True)
class SimulationPlan:
    levels: OutcomeSignal
    allocations: tuple[Decimal, Decimal, Decimal]
    breakeven_mode: str
    costs: SimulationCosts
    trailing_after_tp2: bool
    risk_usd: Decimal


def create_plan_metadata(
    *,
    spread: Decimal,
    slippage: Decimal,
    commission_per_lot: Decimal,
    contract_size: Decimal,
    risk_distance: Decimal,
    risk_usd: Decimal,
    trailing: bool,
) -> dict[str, Any]:
    """XAUUSD quote USD, estimated round-trip commission USD/lot."""
    if contract_size <= 0 or risk_distance <= 0 or risk_usd <= 0:
        raise ValueError("invalid simulation risk units")
    return {
        "version": VERSION,
        "entry_type": "PRICE_TOUCH",
        "quote_model": "BID_FIXED_SPREAD_ESTIMATE",
        "spread_price": str(spread),
        "slippage_price_per_fill": str(slippage),
        "commission_r_round_trip": str(
            commission_per_lot / contract_size / risk_distance
        ),
        "swap_r_per_day": None,
        "cost_source": "ESTIMATED_SWAP_UNKNOWN",
        "risk_usd": str(risk_usd),
        "trailing": "M15_CONFIRMED_3_BAR_SWING" if trailing else "NONE",
    }


def read_plan(signal: Signal) -> SimulationPlan:
    meta = signal.performance_metadata or {}
    p = meta.get("simulation_plan")
    if not isinstance(p, dict) or p.get("version") != VERSION:
        raise ValueError("original plan incomplete or legacy; replay separately")
    if (
        p.get("entry_type") != "PRICE_TOUCH"
        or p.get("quote_model") != "BID_FIXED_SPREAD_ESTIMATE"
    ):
        raise ValueError("unsupported entry or quote model")
    if p.get("trailing") not in {"NONE", "M15_CONFIRMED_3_BAR_SWING"}:
        raise ValueError("unsupported trailing mode")
    if signal.direction not in {"BUY", "SELL"}:
        raise ValueError("invalid direction")
    direction: Literal["BUY", "SELL"] = "BUY" if signal.direction == "BUY" else "SELL"
    entry = signal.entry_max if direction == "BUY" else signal.entry_min
    levels = OutcomeSignal(
        direction,
        entry,
        signal.stop_loss,
        signal.take_profit_1,
        signal.take_profit_2,
        signal.take_profit_3,
        signal.generated_at,
        signal.expires_at,
    )
    actual_targets = [
        v
        for v in (levels.take_profit_1, levels.take_profit_2, levels.take_profit_3)
        if v is not None
    ]
    if not actual_targets or signal.take_profit != actual_targets[-1]:
        raise ValueError("final target differs from plan")
    raw = meta.get("partial_tp_allocations")
    if not isinstance(raw, list) or len(raw) != 3:
        raise ValueError("missing allocations")
    allocations = (Decimal(str(raw[0])), Decimal(str(raw[1])), Decimal(str(raw[2])))
    costs = SimulationCosts(
        Decimal(p["spread_price"]),
        Decimal(p["slippage_price_per_fill"]),
        Decimal(p["commission_r_round_trip"]),
        Decimal(p["swap_r_per_day"]) if p.get("swap_r_per_day") is not None else None,
    )
    be = str(meta["breakeven_mode"])
    validate_plan(levels, allocations, be, costs)
    risk_usd = Decimal(p["risk_usd"])
    if not risk_usd.is_finite() or risk_usd <= 0:
        raise ValueError("invalid nominal risk")
    return SimulationPlan(
        levels,
        allocations,
        be,
        costs,
        p["trailing"] == "M15_CONFIRMED_3_BAR_SWING",
        risk_usd,
    )
