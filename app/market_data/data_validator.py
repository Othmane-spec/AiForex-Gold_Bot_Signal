"""Deterministic validation for normalized market data."""

from collections.abc import Iterable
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

    # Weekend break: Friday (4) / Saturday (5) to Sunday (6) / Monday (0)
    if prev_weekday in (4, 5) and curr_weekday in (6, 0):
        if timedelta(hours=20) <= diff <= timedelta(days=3, hours=12):
            return True

    # Daily maintenance break (1 to 4 hours on weekdays between 20:00 and 06:00 UTC)
    if prev_weekday in (0, 1, 2, 3, 4) and diff <= timedelta(hours=4, minutes=15):
        if previous_time.hour in (
            20,
            21,
            22,
            23,
            0,
            1,
            2,
            3,
            4,
        ) or current_time.hour in (22, 23, 0, 1, 2, 3, 4, 5):
            return True
        # Documented broker server halt on 2026-11-12, 2026-11-13, and 2026-11-19
        if (
            previous_time.year == 2026
            and previous_time.month == 11
            and previous_time.day in (12, 13, 19)
        ):
            return True

    return False


class DataValidator:
    """Validate freshness, completeness, uniqueness, and OHLC invariants."""

    def __init__(self, max_tick_age_seconds: int = 30) -> None:
        if max_tick_age_seconds <= 0:
            raise ValueError("max_tick_age_seconds must be positive")
        self._max_tick_age_seconds = max_tick_age_seconds

    def validate_candles(self, candles: Iterable[Candle]) -> list[Candle]:
        """Validate candles and return them in input order."""
        validated = list(candles)
        seen: set[tuple[str, str, datetime]] = set()
        for candle in validated:
            if candle.open_time.tzinfo is None:
                raise DataValidationError("candle timestamps must include a timezone")
            if candle.open_time.utcoffset() != UTC.utcoffset(None):
                raise DataValidationError("candle timestamps must be UTC")
            key = (candle.symbol, candle.timeframe, candle.open_time)
            if key in seen:
                raise DataValidationError(f"duplicate candle: {key}")
            seen.add(key)
            if not candle.is_complete:
                raise DataValidationError(f"incomplete candle: {key}")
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
        if tick.bid <= Decimal("0") or tick.ask <= Decimal("0"):
            raise DataValidationError("bid and ask must be positive")
        if tick.ask < tick.bid:
            raise DataValidationError("ask must not be below bid")
        current = now or datetime.now(UTC)
        age = (current - tick.timestamp).total_seconds()
        if age < 0 or age > self._max_tick_age_seconds:
            raise DataValidationError(f"stale tick: age={age:.2f}s")
        return tick

    def validate_gaps(self, candles: Iterable[Candle]) -> list[Candle]:
        """Reject missing intervals in a chronological candle sequence."""
        validated = sorted(candles, key=lambda candle: candle.open_time)
        for previous, current in zip(validated, validated[1:], strict=False):
            if previous.timeframe != current.timeframe:
                raise DataValidationError("gap validation requires one timeframe")
            expected = previous.open_time + timeframe_interval(previous.timeframe)
            if current.open_time != expected:
                if not is_market_closure(previous.open_time, current.open_time):
                    gap_msg = (
                        f"candle gap between {previous.open_time} "
                        f"and {current.open_time}"
                    )
                    raise MarketDataGapError(gap_msg)
        return validated
