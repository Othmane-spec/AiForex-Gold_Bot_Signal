"""Conservative outcome evaluation for manual and simulated XAUUSD trades."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal


@dataclass(frozen=True, slots=True)
class OutcomeCandle:
    """Chronological OHLC data used by the evaluator."""

    timestamp: datetime
    high: Decimal
    low: Decimal


@dataclass(frozen=True, slots=True)
class OutcomeSignal:
    """Price levels and lifecycle window of one signal."""

    direction: Literal["BUY", "SELL"]
    entry: Decimal
    stop_loss: Decimal
    take_profit_1: Decimal
    take_profit_2: Decimal
    take_profit_3: Decimal | None
    generated_at: datetime
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class OutcomeExit:
    target: str
    price: Decimal
    allocation: Decimal
    realized_r: Decimal
    occurred_at: datetime


@dataclass(frozen=True, slots=True)
class OutcomeResult:
    status: str
    outcome: str
    entry_price: Decimal | None
    opened_at: datetime | None
    closed_at: datetime | None
    realized_r: Decimal
    exits: tuple[OutcomeExit, ...]
    reason: str | None = None
    mfe: Decimal = Decimal("0")
    mae: Decimal = Decimal("0")
    bars_held: int = 0
    mfe_r: Decimal = Decimal("0")
    mae_r: Decimal = Decimal("0")
    reversal_after_tp1: bool = False


class AmbiguousCandleError(ValueError):
    """Raised when a candle touches SL and TP without determinable ordering."""


def evaluate_simulated_signal(
    signal: OutcomeSignal,
    candles: list[OutcomeCandle],
    *,
    allocations: tuple[Decimal, Decimal, Decimal] = (
        Decimal("0.40"),
        Decimal("0.35"),
        Decimal("0.25"),
    ),
) -> OutcomeResult:
    """Evaluate one signal without assuming a favorable intrabar order."""
    if signal.direction not in {"BUY", "SELL"}:
        raise ValueError("direction must be BUY or SELL")
    if len(allocations) != 3 or sum(allocations) != Decimal("1"):
        raise ValueError("TP allocations must contain three values summing to 1")
    ordered = [c for c in candles if signal.generated_at <= c.timestamp]
    entry_candle = next(
        (
            c
            for c in ordered
            if c.timestamp <= signal.expires_at and c.low <= signal.entry <= c.high
        ),
        None,
    )
    if entry_candle is None:
        return OutcomeResult(
            "EXPIRED",
            "EXPIRED",
            None,
            None,
            None,
            Decimal("0"),
            (),
            "entry not reached before expiry",
        )

    targets = (
        ("TP1", signal.take_profit_1, allocations[0]),
        ("TP2", signal.take_profit_2, allocations[1]),
        ("TP3", signal.take_profit_3, allocations[2]),
    )
    remaining = Decimal("1")
    exits: list[OutcomeExit] = []
    entry = signal.entry
    risk = abs(entry - signal.stop_loss)
    if risk <= 0:
        raise ValueError("stop loss must differ from entry")

    current_stop = signal.stop_loss
    is_breakeven = False
    max_fav = Decimal("0")
    max_adv = Decimal("0")
    bars_held = 0

    for candle in ordered[ordered.index(entry_candle) :]:
        bars_held += 1
        if signal.direction == "BUY":
            fav = max(Decimal("0"), candle.high - entry)
            adv = max(Decimal("0"), entry - candle.low)
        else:
            fav = max(Decimal("0"), entry - candle.low)
            adv = max(Decimal("0"), candle.high - entry)
        if fav > max_fav:
            max_fav = fav
        if adv > max_adv:
            max_adv = adv

        hit_stop = (
            candle.low <= current_stop
            if signal.direction == "BUY"
            else candle.high >= current_stop
        )
        pending = [
            (target_name, target_price, alloc)
            for target_name, target_price, alloc in targets
            if target_price is not None and target_name not in {e.target for e in exits}
        ]
        hit_targets = [
            (target_name, target_price, alloc)
            for target_name, target_price, alloc in pending
            if (
                candle.high >= target_price
                if signal.direction == "BUY"
                else candle.low <= target_price
            )
        ]
        if hit_stop and hit_targets:
            mfe_r = (
                (max_fav / risk).quantize(Decimal("0.01")) if risk > 0 else Decimal("0")
            )
            mae_r = (
                (max_adv / risk).quantize(Decimal("0.01")) if risk > 0 else Decimal("0")
            )
            return OutcomeResult(
                "AMBIGUOUS",
                "AMBIGUOUS",
                entry,
                entry_candle.timestamp,
                candle.timestamp,
                Decimal("0"),
                tuple(exits),
                "SL and TP touched in the same candle",
                mfe=max_fav,
                mae=max_adv,
                bars_held=bars_held,
                mfe_r=mfe_r,
                mae_r=mae_r,
                reversal_after_tp1=is_breakeven,
            )
        if hit_stop:
            exit_target = "BE" if is_breakeven else "SL"
            exit_price = entry if is_breakeven else signal.stop_loss
            realized_exit_r = (
                Decimal("0") if is_breakeven else (Decimal("-1") * remaining)
            )
            exits.append(
                OutcomeExit(
                    exit_target,
                    exit_price,
                    remaining,
                    realized_exit_r,
                    candle.timestamp,
                )
            )
            return _final_result(
                signal,
                entry_candle.timestamp,
                candle.timestamp,
                entry,
                exits,
                max_fav,
                max_adv,
                bars_held,
                risk,
                is_breakeven,
            )
        for target, price, allocation in hit_targets:
            assert price is not None
            applied = min(allocation, remaining)
            distance = (price - entry) if signal.direction == "BUY" else (entry - price)
            exits.append(
                OutcomeExit(
                    target, price, applied, distance / risk * applied, candle.timestamp
                )
            )
            remaining -= applied
            if target == "TP1":
                current_stop = entry
                is_breakeven = True
            if remaining <= 0:
                return _final_result(
                    signal,
                    entry_candle.timestamp,
                    candle.timestamp,
                    entry,
                    exits,
                    max_fav,
                    max_adv,
                    bars_held,
                    risk,
                    False,
                )
    mfe_r = (max_fav / risk).quantize(Decimal("0.01")) if risk > 0 else Decimal("0")
    mae_r = (max_adv / risk).quantize(Decimal("0.01")) if risk > 0 else Decimal("0")
    return OutcomeResult(
        "OPEN",
        "OPEN",
        entry,
        entry_candle.timestamp,
        None,
        sum((e.realized_r for e in exits), Decimal("0")),
        tuple(exits),
        "trade remains open",
        mfe=max_fav,
        mae=max_adv,
        bars_held=bars_held,
        mfe_r=mfe_r,
        mae_r=mae_r,
        reversal_after_tp1=False,
    )


def _final_result(
    signal: OutcomeSignal,
    opened_at: datetime,
    closed_at: datetime,
    entry: Decimal,
    exits: list[OutcomeExit],
    max_fav: Decimal = Decimal("0"),
    max_adv: Decimal = Decimal("0"),
    bars_held: int = 0,
    risk: Decimal = Decimal("1"),
    reversal_after_tp1: bool = False,
) -> OutcomeResult:
    realized = sum((e.realized_r for e in exits), Decimal("0"))
    has_tp = any(e.target.startswith("TP") for e in exits)
    full_tp = any(e.target == "TP3" for e in exits)
    outcome = (
        "WIN"
        if realized > 0 and full_tp
        else "PARTIAL_WIN"
        if has_tp and realized > 0
        else "BREAK_EVEN"
        if realized == 0
        else "LOSS"
    )
    mfe_r = (max_fav / risk).quantize(Decimal("0.01")) if risk > 0 else Decimal("0")
    mae_r = (max_adv / risk).quantize(Decimal("0.01")) if risk > 0 else Decimal("0")
    return OutcomeResult(
        "CLOSED",
        outcome,
        entry,
        opened_at,
        closed_at,
        realized,
        tuple(exits),
        mfe=max_fav,
        mae=max_adv,
        bars_held=bars_held,
        mfe_r=mfe_r,
        mae_r=mae_r,
        reversal_after_tp1=reversal_after_tp1,
    )
