"""Fail-closed checks on the actual candle frames consumed by strategies."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pandas as pd

from app.analysis.indicators import EMA200_WARMUP_BARS
from app.market_data.candle_collector import timeframe_interval
from app.market_data.data_validator import DataValidator
from app.market_data.errors import DataValidationError
from app.market_data.qualified_history import (
    is_qualified_xau_historical_gap,
    validate_historical_coverage,
)
from app.market_data.types import Candle


def validate_ema200_history(
    symbol: str,
    h1: pd.DataFrame,
    m15: pd.DataFrame,
    now: datetime,
    qualified_since: datetime | None,
) -> None:
    """Do not extrapolate a current UTC offset into unqualified history."""
    if qualified_since is None or qualified_since.utcoffset() != timedelta(0):
        raise DataValidationError(
            "EMA200 UTC qualification boundary missing or invalid"
        )
    for timeframe, frame in (("H1", h1), ("M15", m15)):
        if len(frame) != EMA200_WARMUP_BARS:
            raise DataValidationError(f"{timeframe}: 1250 qualified candles required")
        if not isinstance(frame.index, pd.DatetimeIndex) or frame.index.tz is None:
            raise DataValidationError(f"{timeframe}: UTC history required")
        if frame.index[0] < qualified_since:
            raise DataValidationError(
                f"{timeframe}: warm-up crosses unqualified history"
            )
    validate_decision_frames(symbol, h1, m15, now, qualified_history=True)


def expected_open(now: datetime, timeframe: str) -> datetime:
    if now.tzinfo is None or now.utcoffset() != timedelta(0):
        raise DataValidationError("decision time must be UTC")
    boundary = now.replace(second=0, microsecond=0)
    minute = 0 if timeframe == "H1" else boundary.minute // 15 * 15
    return boundary.replace(minute=minute) - timeframe_interval(timeframe)


def validate_decision_frames(
    symbol: str,
    h1: pd.DataFrame,
    m15: pd.DataFrame,
    now: datetime,
    *,
    qualified_history: bool = False,
) -> None:
    """Check persisted snapshots, including OHLC agreement on overlapping full hours."""
    validator = DataValidator()
    required = {"open", "high", "low", "close", "tick_volume", "is_complete"}
    for timeframe, frame in (("H1", h1), ("M15", m15)):
        if len(frame) < 200 or not required.issubset(frame.columns):
            raise DataValidationError(f"insufficient or incomplete {timeframe} history")
        if not isinstance(frame.index, pd.DatetimeIndex) or frame.index.tz is None:
            raise DataValidationError(f"{timeframe} index must be UTC")
        candles = []
        for ts, (_, row) in zip(frame.index, frame.iterrows(), strict=True):
            if pd.isna(ts) or ts.utcoffset() != timedelta(0):
                raise DataValidationError(f"invalid {timeframe} timestamp")
            volume = Decimal(str(row["tick_volume"]))
            if (
                not volume.is_finite()
                or volume < 0
                or volume != volume.to_integral_value()
            ):
                raise DataValidationError(f"invalid {timeframe} volume")
            candles.append(
                Candle(
                    symbol,
                    timeframe,
                    ts.to_pydatetime().astimezone(UTC),
                    Decimal(str(row["open"])),
                    Decimal(str(row["high"])),
                    Decimal(str(row["low"])),
                    Decimal(str(row["close"])),
                    int(volume),
                    None,
                    bool(row["is_complete"] == True),  # noqa: E712
                )
            )
        validator.validate_candles(candles, now=now)
        if qualified_history and symbol.upper() == "XAUUSD":
            validate_historical_coverage(frame.index, timeframe)
            validator.validate_gaps(candles, allow_gap=is_qualified_xau_historical_gap)
        else:
            validator.validate_gaps(candles)
        if candles[-1].open_time != expected_open(now, timeframe):
            raise DataValidationError(f"stale or unexpected {timeframe} candle")

    compared = 0
    assert isinstance(m15.index, pd.DatetimeIndex)
    for hour, group in m15.groupby(m15.index.floor("h")):
        if len(group) != 4 or hour not in h1.index:
            continue
        parent = h1.loc[hour]
        expected = (
            group.iloc[0]["open"],
            group["high"].max(),
            group["low"].min(),
            group.iloc[-1]["close"],
        )
        observed = tuple(parent[field] for field in ("open", "high", "low", "close"))
        if observed != expected:
            raise DataValidationError(f"H1/M15 OHLC mismatch at {hour}")
        compared += 1
    if compared == 0:
        raise DataValidationError("H1/M15 have no complete overlapping hour")
