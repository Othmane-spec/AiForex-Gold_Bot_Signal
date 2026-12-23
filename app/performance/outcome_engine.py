"""Causal price-touch simulation with explicit costs and coverage."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal

ZERO = Decimal("0")
ONE = Decimal("1")
PRECISION = Decimal("0.0000000001")
VERSION = "causal-v2"


def utc(value: datetime) -> datetime:
    return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class OutcomeCandle:
    timestamp: datetime
    high: Decimal
    low: Decimal
    open: Decimal | None = None
    close: Decimal | None = None


@dataclass(frozen=True, slots=True)
class OutcomeSignal:
    direction: Literal["BUY", "SELL"]
    entry: Decimal
    stop_loss: Decimal
    take_profit_1: Decimal | None
    take_profit_2: Decimal | None
    take_profit_3: Decimal | None
    generated_at: datetime
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class SimulationCosts:
    """Estimated fixed bid/ask spread, per-fill slippage and round-trip fee in R."""

    spread: Decimal = ZERO
    slippage: Decimal = ZERO
    commission_r: Decimal = ZERO
    swap_r_per_day: Decimal | None = None


@dataclass(frozen=True, slots=True)
class OutcomeExit:
    target: str
    price: Decimal
    allocation: Decimal
    realized_r: Decimal
    occurred_at: datetime
    gross_r: Decimal = ZERO
    cost_r: Decimal = ZERO


@dataclass(frozen=True, slots=True)
class OutcomeResult:
    status: str
    outcome: str
    entry_price: Decimal | None
    opened_at: datetime | None
    closed_at: datetime | None
    realized_r: Decimal | None
    exits: tuple[OutcomeExit, ...]
    reason: str | None = None
    mfe: Decimal = ZERO
    mae: Decimal = ZERO
    bars_held: int = 0
    mfe_r: Decimal = ZERO
    mae_r: Decimal = ZERO
    reversal_after_tp1: bool = False


class AmbiguousCandleError(ValueError):
    """Order of price touches is not inferable."""


def validate_plan(
    signal: OutcomeSignal,
    allocations: tuple[Decimal, Decimal, Decimal],
    breakeven_mode: str,
    costs: SimulationCosts,
) -> list[tuple[str, Decimal, Decimal]]:
    if signal.direction not in {"BUY", "SELL"}:
        raise ValueError("invalid direction")
    if utc(signal.expires_at) <= utc(signal.generated_at):
        raise ValueError("expiry must follow generation")
    if any(not p.is_finite() or p <= ZERO for p in (signal.entry, signal.stop_loss)):
        raise ValueError("invalid entry or stop")
    sign = ONE if signal.direction == "BUY" else -ONE
    if (signal.entry - signal.stop_loss) * sign <= ZERO:
        raise ValueError("stop must be on risk side")
    if (
        len(allocations) != 3
        or any(
            not a.is_finite() or a < ZERO or a != a.quantize(Decimal("0.000001"))
            for a in allocations
        )
        or sum(allocations) != ONE
    ):
        raise ValueError("allocations must be nonnegative and sum to one")
    targets = []
    previous = signal.entry
    absent = False
    for i, (p, a) in enumerate(
        zip(
            (signal.take_profit_1, signal.take_profit_2, signal.take_profit_3),
            allocations,
            strict=True,
        ),
        1,
    ):
        if p is None:
            absent = True
            if a != ZERO:
                raise ValueError("absent target has an allocation")
            continue
        if (
            absent
            or not p.is_finite()
            or p <= ZERO
            or (p - previous) * sign <= ZERO
            or a <= ZERO
        ):
            raise ValueError(
                "present targets must be contiguous, ordered and allocated"
            )
        targets.append((f"TP{i}", p, a))
        previous = p
    if not targets or breakeven_mode not in {"NONE", *(t[0] for t in targets)}:
        raise ValueError("invalid targets or breakeven mode")
    for value in (costs.spread, costs.slippage, costs.commission_r):
        if not value.is_finite() or value < ZERO:
            raise ValueError("invalid cost")
    if costs.swap_r_per_day is not None and not costs.swap_r_per_day.is_finite():
        raise ValueError("invalid swap")
    return targets


def evaluate_simulated_signal(
    signal: OutcomeSignal,
    candles: list[OutcomeCandle],
    *,
    allocations: tuple[Decimal, Decimal, Decimal] = (
        Decimal("0.40"),
        Decimal("0.35"),
        Decimal("0.25"),
    ),
    breakeven_mode: str = "TP1",
    as_of: datetime | None = None,
    interval: timedelta = timedelta(minutes=15),
    expected_open: Callable[[datetime], bool] | None = None,
    costs: SimulationCosts = SimulationCosts(),
    trailing_after_tp2: bool = False,
) -> OutcomeResult:
    """Use closed bars only, with no assumed favorable intrabar path.

    Price-touch entry (ask BUY, bid SELL); exits use the opposite quote.
    Bar-close times denote observations, not exact execution timestamps.
    A trusted calendar may exclude closed sessions. Missing bars block
    conclusions. Smaller complete bars (M1) can resolve some ambiguity.
    """
    targets = validate_plan(signal, allocations, breakeven_mode, costs)
    if interval not in (
        timedelta(minutes=1),
        timedelta(minutes=15),
        timedelta(hours=1),
    ):
        raise ValueError("unsupported interval")
    if trailing_after_tp2 and (len(targets) != 3 or interval != timedelta(minutes=15)):
        raise ValueError("trailing requires three targets and M15 observations")
    as_of = utc(as_of or datetime.now(UTC))
    generated, expiry = utc(signal.generated_at), utc(signal.expires_at)
    sign = ONE if signal.direction == "BUY" else -ONE
    risk = abs(signal.entry - signal.stop_loss)
    entry_fill = signal.entry + sign * costs.slippage
    if entry_fill <= ZERO:
        raise ValueError("invalid entry fill")
    entry_shift = costs.spread if sign == ONE else ZERO
    exit_shift = ZERO if sign == ONE else costs.spread
    opened: datetime | None = None
    exits: list[OutcomeExit] = []
    remaining = ONE
    stop = signal.stop_loss
    bars_held = 0
    max_fav = max_adv = ZERO
    previous_bars: list[OutcomeCandle] = []
    stop_label = "SL"

    def result(
        status: str, reason: str, closed: datetime | None = None
    ) -> OutcomeResult:
        net = sum((e.realized_r for e in exits), ZERO)
        outcome = status
        if status == "CLOSED":
            outcome = (
                "WIN"
                if net > ZERO and all(e.target.startswith("TP") for e in exits)
                else "PARTIAL_WIN"
                if net > ZERO
                else "BREAK_EVEN"
                if net == ZERO
                else "LOSS"
            )
        return OutcomeResult(
            status,
            outcome,
            entry_fill if opened is not None else None,
            opened,
            closed,
            net if status in {"CLOSED", "OPEN", "EXPIRED"} else None,
            tuple(exits),
            reason,
            max_fav,
            max_adv,
            bars_held,
            (max_fav / risk).quantize(Decimal("0.01")),
            (max_adv / risk).quantize(Decimal("0.01")),
            stop_label == "BE" and any(e.target == "TP1" for e in exits),
        )

    def add_exit(
        label: str, level: Decimal, alloc: Decimal, observed: datetime
    ) -> None:
        nonlocal remaining
        price = level - sign * costs.slippage
        gross = (((level - signal.entry) * sign / risk) * alloc).quantize(PRECISION)
        # Spread is incorporated into quote-touch conditions; do not subtract it twice.
        fee = (costs.slippage * 2 / risk + costs.commission_r) * alloc
        if costs.swap_r_per_day is not None and opened is not None:
            fee += costs.swap_r_per_day * (observed.date() - opened.date()).days * alloc
        fee = fee.quantize(PRECISION)
        exits.append(
            OutcomeExit(label, price, alloc, gross - fee, observed, gross, fee)
        )
        remaining -= alloc

    epoch = datetime(1970, 1, 1, tzinfo=UTC)
    start = epoch + ((generated - epoch) // interval) * interval
    relevant = [
        c
        for c in candles
        if start <= utc(c.timestamp) and utc(c.timestamp) + interval <= as_of
    ]
    by_time = {utc(c.timestamp): c for c in relevant}
    if len(by_time) != len(relevant) or any((t - epoch) % interval for t in by_time):
        return result("DATA_UNAVAILABLE", "duplicate or off-grid candles")
    if as_of < generated:
        return result("PENDING", "signal not generated at cutoff")
    cur = start
    while cur < as_of:
        if opened is None and cur >= expiry:
            return result(
                "EXPIRED", "entry not reached with full coverage before expiry"
            )
        if expected_open is not None and not expected_open(cur):
            if cur in by_time:
                return result("DATA_UNAVAILABLE", "unexpected candle outside calendar")
            cur += interval
            previous_bars.clear()
            continue
        end = cur + interval
        if end > as_of:
            break
        c = by_time.get(cur)
        if c is None:
            return result(
                "DATA_UNAVAILABLE", "missing expected closed candle: " + cur.isoformat()
            )
        prices = [c.high, c.low] + [x for x in (c.open, c.close) if x is not None]
        if (
            any(not p.is_finite() or p <= ZERO for p in prices)
            or c.high < c.low
            or any(not c.low <= p <= c.high for p in prices[2:])
        ):
            return result("DATA_UNAVAILABLE", "invalid OHLC")
        lo, hi = c.low + exit_shift, c.high + exit_shift
        op = c.open + exit_shift if c.open is not None else None
        entry_at_open = False
        if opened is None:
            touched = c.low + entry_shift <= signal.entry <= c.high + entry_shift
            if not touched:
                cur = end
                continue
            entry_at_open = (
                c.open is not None
                and c.open + entry_shift == signal.entry
                and generated <= cur < expiry
            )
            if not entry_at_open and (cur < generated or end > expiry):
                return result("AMBIGUOUS", "entry touch overlaps generation or expiry")
            opened = cur if entry_at_open else end
            entering = True
        else:
            entering = False

        # Three completed M15 bars confirm a swing. Ratchet on the next bar.
        if (
            trailing_after_tp2
            and any(e.target == "TP2" for e in exits)
            and len(previous_bars) >= 3
        ):
            a, b, d = previous_bars[-3:]
            candidate = b.low + exit_shift if sign == ONE else b.high + exit_shift
            swing = (
                b.low < min(a.low, d.low)
                if sign == ONE
                else b.high > max(a.high, d.high)
            )
            if swing and (candidate - stop) * sign > ZERO:
                stop, stop_label = candidate, "TRAIL"

        def stop_touched(level: Decimal, low: Decimal = lo, high: Decimal = hi) -> bool:
            return low <= level if sign == ONE else high >= level

        hit_stop = stop_touched(stop)
        pending = [t for t in targets if t[0] not in {e.target for e in exits}]
        hits = [t for t in pending if (hi >= t[1] if sign == ONE else lo <= t[1])]
        if entering and not entry_at_open and (hit_stop or hits):
            # The entry is reached, but chronology of exits is unprovable.
            return result("AMBIGUOUS", "entry and exit touched in same bar")
        bars_held += 1
        # Excursions are lower bounds from complete bars held, not exact MFE/MAE.
        if not entering and not hit_stop and not hits:
            max_fav = max(
                max_fav, (hi - entry_fill) if sign == ONE else (entry_fill - lo)
            )
            max_adv = max(
                max_adv, (entry_fill - lo) if sign == ONE else (hi - entry_fill)
            )
        if (
            op is not None
            and (op - stop) * sign <= ZERO
            and (not entering or entry_at_open)
        ):
            add_exit(stop_label, op, remaining, cur)
            return result("CLOSED", "stop at opening quote (gap possible)", cur)
        if hit_stop and hits:
            return result("AMBIGUOUS", "SL and TP touched in same bar")
        if hit_stop:
            add_exit(stop_label, stop, remaining, end)
            return result("CLOSED", "stop touched", end)
        # Reversal to newly activated BE after TP may occur in this same bar.
        if (
            hits
            and stop_touched(entry_fill)
            and any(
                t[0] == breakeven_mode
                and sum(x[2] for x in hits if x[0] <= t[0]) < remaining
                for t in hits
            )
        ):
            return result(
                "AMBIGUOUS", "TP and newly activated BE may reverse in same bar"
            )
        for label, price, alloc in hits:
            add_exit(label, price, alloc, end)
            if remaining == ZERO:
                return result("CLOSED", "all actual targets filled", end)
            if label == breakeven_mode:
                stop, stop_label = entry_fill, "BE"
        previous_bars.append(c)
        previous_bars = previous_bars[-3:]
        cur = end
    if opened is not None:
        return result("OPEN", "position remains open at cutoff")
    if cur >= expiry:
        return result("EXPIRED", "entry not reached with full coverage before expiry")
    if as_of >= expiry:
        return result(
            "DATA_UNAVAILABLE", "expiry window not covered by closed observations"
        )
    return result("PENDING", "awaiting entry or expiration")
