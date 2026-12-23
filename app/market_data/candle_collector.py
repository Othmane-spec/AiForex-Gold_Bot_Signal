"""Candle collection and normalized conversion."""

from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from numbers import Real
from typing import Any

from app.market_data.errors import DataValidationError
from app.market_data.mt5_connector import MT5Gateway
from app.market_data.symbol_mapper import SymbolMapper
from app.market_data.types import Candle

_TIMEFRAME_INTERVALS: dict[str, timedelta] = {
    "M15": timedelta(minutes=15),
    "H1": timedelta(hours=1),
}


def timeframe_interval(timeframe: str) -> timedelta:
    """Return the supported candle duration."""
    try:
        return _TIMEFRAME_INTERVALS[timeframe.upper()]
    except KeyError as exc:
        raise ValueError(f"unsupported collection timeframe: {timeframe}") from exc


class CandleCollector:
    """Collect broker candles through the adapter and validate them."""

    def __init__(
        self,
        gateway: MT5Gateway,
        symbol_mapper: SymbolMapper,
    ) -> None:
        self._gateway = gateway
        self._symbol_mapper = symbol_mapper

    def collect(
        self,
        canonical_symbol: str,
        timeframe: str,
        start: datetime,
        end: datetime,
    ) -> Sequence[Any]:
        """Return raw rows for a mapped canonical symbol."""
        broker_symbol = self._symbol_mapper.resolve(canonical_symbol)
        return self._gateway.get_rates(broker_symbol, timeframe, start, end)

    @staticmethod
    def normalize(
        rows: Sequence[Any],
        canonical_symbol: str,
        timeframe: str,
        now: datetime | None = None,
    ) -> list[Candle]:
        """Convert MT5 row mappings into typed candles."""
        interval = timeframe_interval(timeframe)
        current = now or datetime.now(UTC)
        if current.tzinfo is None or current.utcoffset() != UTC.utcoffset(None):
            raise ValueError("now must be timezone-aware UTC")

        normalized: list[Candle] = []
        for row in rows:
            open_time = CandleCollector._timestamp(CandleCollector._field(row, "time"))
            explicit_completion = CandleCollector._field(
                row, "is_complete", default=None
            )
            volume = Decimal(str(CandleCollector._field(row, "tick_volume")))
            if (
                not volume.is_finite()
                or volume < 0
                or volume != volume.to_integral_value()
            ):
                raise DataValidationError("invalid MT5 tick volume")
            normalized.append(
                Candle(
                    symbol=canonical_symbol,
                    timeframe=timeframe.upper(),
                    open_time=open_time,
                    open=Decimal(str(CandleCollector._field(row, "open"))),
                    high=Decimal(str(CandleCollector._field(row, "high"))),
                    low=Decimal(str(CandleCollector._field(row, "low"))),
                    close=Decimal(str(CandleCollector._field(row, "close"))),
                    tick_volume=int(volume),
                    spread=(
                        Decimal(str(CandleCollector._field(row, "spread")))
                        if CandleCollector._field(row, "spread", default=None)
                        is not None
                        else None
                    ),
                    is_complete=(
                        open_time + interval <= current
                        and (explicit_completion is None or bool(explicit_completion))
                    ),
                ),
            )
        return normalized

    @staticmethod
    def _field(row: Any, name: str, default: Any = ...) -> Any:
        """Read fields from mappings and MT5 numpy structured records."""
        if isinstance(row, Mapping):
            if name in row:
                return row[name]
        else:
            try:
                return row[name]
            except (IndexError, KeyError, TypeError, ValueError):
                pass
        if default is not ...:
            return default
        raise KeyError(f"missing MT5 candle field: {name}")

    @staticmethod
    def _timestamp(value: Any) -> datetime:
        """Normalize MT5 epoch values and datetime values to UTC."""
        if isinstance(value, datetime):
            if value.tzinfo is None:
                raise ValueError("candle timestamps must include a timezone")
            return value.astimezone(UTC)
        if isinstance(value, Real):
            return datetime.fromtimestamp(float(value), tz=UTC)
        raise ValueError("candle timestamp must be an epoch or datetime")
