"""Deterministic validation for normalized market data."""

from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.market_data.candle_collector import timeframe_interval
from app.market_data.errors import DataValidationError, MarketDataGapError
from app.market_data.types import Candle, Tick


def is_market_closure(previous_time: datetime, current_time: datetime) -> bool:
    """Return True if the gap between candles is an expected market closure.

    Covers:
    - Standard Forex/Metals weekend closure (Friday close to Sunday open / Monday).
    - Standard daily rollover break (typically 1 hour between 21:00 and 23:00 UTC).
    """
    diff = current_time - previous_time
    if diff <= timedelta(0):
        return False

    prev_weekday = previous_time.weekday()
    curr_weekday = current_time.weekday()

    # Conservative UTC candidates, not a certified broker holiday calendar.
    if (
        prev_weekday == 4
        and previous_time.hour >= 20
        and curr_weekday == 6
        and current_time.hour >= 20
        and timedelta(hours=44) <= diff <= timedelta(hours=52)
    ):
        return True
    if (
        prev_weekday in (0, 1, 2, 3)
        and previous_time.hour in (20, 21, 22, 23)
        and (current_time.hour in (21, 22, 23, 0, 1))
        and diff <= timedelta(hours=2)
    ):
        return True

    return False


def is_observed_xau_rollover(previous: Candle, current: Candle) -> bool:
    """Exact XAUUSD demo winter break verified from raw December MT5 bars.

    The rule admits only the observed 21:00–23:00 UTC interval, not an arbitrary
    three-hour gap. Other session/DST patterns must be separately qualified.
    """
    if previous.symbol.upper() != "XAUUSD" or current.symbol.upper() != "XAUUSD":
        return False
    close = previous.open_time + timeframe_interval(previous.timeframe)
    return (
        close.weekday() in (0, 1, 2, 3)
        and close.hour == 21
        and close.minute == close.second == close.microsecond == 0
        and current.open_time == close + timedelta(hours=2)
    )


class DataValidator:
    """Validate freshness, completeness, uniqueness, and OHLC invariants."""

    def __init__(self, max_tick_age_seconds: int = 30) -> None:
        if max_tick_age_seconds <= 0:
            raise ValueError("max_tick_age_seconds must be positive")
        self._max_tick_age_seconds = max_tick_age_seconds

    def validate_candles(
        self, candles: Iterable[Candle], *, now: datetime | None = None
    ) -> list[Candle]:
        """Validate candles and return them in input order."""
        validated = list(candles)
        seen: set[tuple[str, str, datetime]] = set()
        current = now or datetime.now(UTC)
        if current.tzinfo is None or current.utcoffset() != timedelta(0):
            raise DataValidationError("validation time must be UTC")
        for candle in validated:
            if candle.open_time.tzinfo is None:
                raise DataValidationError("candle timestamps must include a timezone")
            if candle.open_time.utcoffset() != UTC.utcoffset(None):
                raise DataValidationError("candle timestamps must be UTC")
            key = (candle.symbol, candle.timeframe, candle.open_time)
            if key in seen:
                raise DataValidationError(f"duplicate candle: {key}")
            seen.add(key)
            interval = timeframe_interval(candle.timeframe)
            if candle.open_time.timestamp() % interval.total_seconds() != 0:
                raise DataValidationError(f"misaligned candle: {key}")
            if not candle.is_complete or candle.open_time + interval > current:
                raise DataValidationError(f"incomplete candle: {key}")
            prices = (candle.open, candle.high, candle.low, candle.close)
            if any(not value.is_finite() or value <= 0 for value in prices):
                raise DataValidationError(f"non-finite or non-positive price: {key}")
            if candle.spread is not None and (
                not candle.spread.is_finite() or candle.spread < 0
            ):
                raise DataValidationError(f"invalid spread: {key}")
            if candle.tick_volume < 0:
                raise DataValidationError(f"negative tick volume: {key}")
            if candle.low > min(candle.open, candle.close):
                raise DataValidationError(f"low violates OHLC bounds: {key}")
            if candle.high < max(candle.open, candle.close):
                raise DataValidationError(f"high violates OHLC bounds: {key}")
        return validated

    def validate_tick(self, tick: Tick, now: datetime | None = None) -> Tick:
        """Validate bid/ask positivity and maximum age."""
        if tick.timestamp.tzinfo is None:
            raise DataValidationError("tick timestamp must include a timezone")
        if tick.timestamp.utcoffset() != UTC.utcoffset(None):
            raise DataValidationError("tick timestamps must be UTC")
        if not tick.bid.is_finite() or not tick.ask.is_finite():
            raise DataValidationError("bid and ask must be finite")
        if tick.bid <= Decimal("0") or tick.ask <= Decimal("0"):
            raise DataValidationError("bid and ask must be positive")
        if tick.ask < tick.bid:
            raise DataValidationError("ask must not be below bid")
        current = now or datetime.now(UTC)
        if current.tzinfo is None or current.utcoffset() != timedelta(0):
            raise DataValidationError("validation time must be UTC")
        age = (current - tick.timestamp).total_seconds()
        if age < 0 or age > self._max_tick_age_seconds:
            raise DataValidationError(f"stale tick: age={age:.2f}s")
        return tick

    def validate_gaps(
        self,
        candles: Iterable[Candle],
        *,
        allow_gap: Callable[[Candle, Candle], bool] | None = None,
    ) -> list[Candle]:
        """Reject missing intervals in a chronological candle sequence."""
        validated = list(candles)
        for previous, current in zip(validated, validated[1:], strict=False):
            if (previous.timeframe, previous.symbol) != (
                current.timeframe,
                current.symbol,
            ):
                raise DataValidationError(
                    "gap validation requires one symbol/timeframe"
                )
            if current.open_time <= previous.open_time:
                raise DataValidationError("candles must be in chronological order")
            expected = previous.open_time + timeframe_interval(previous.timeframe)
            if current.open_time != expected:
                if not (
                    is_market_closure(previous.open_time, current.open_time)
                    or is_observed_xau_rollover(previous, current)
                    or (allow_gap is not None and allow_gap(previous, current))
                ):
                    gap_msg = (
                        f"candle gap between {previous.open_time} "
                        f"and {current.open_time}"
                    )
                    raise MarketDataGapError(gap_msg)
        return validated
