"""Bounded empirical XAUUSD demo calendar corroborated by UTC reference."""

from datetime import timedelta
from functools import lru_cache

import pandas as pd

from app.market_data.candle_collector import timeframe_interval
from app.market_data.errors import DataValidationError
from app.market_data.types import Candle

START = pd.Timestamp("2026-09-01T09:00:00Z")
END = pd.Timestamp("2026-12-21T21:00:00Z")


@lru_cache(maxsize=2)
def qualified_grid(timeframe: str) -> pd.DatetimeIndex:
    times = pd.date_range(START, END - timedelta(minutes=15), freq="15min")
    ny = times.tz_convert("America/New_York")
    close = pd.Series(16, index=times)
    close.loc[
        (times >= pd.Timestamp("2026-10-25T00:00:00Z"))
        & (times < pd.Timestamp("2026-11-01T00:00:00Z"))
    ] = 17
    close_hours = close.to_numpy()
    keep = (
        ((ny.dayofweek <= 3) & ((ny.hour < close_hours) | (ny.hour >= 18)))
        | ((ny.dayofweek == 4) & (ny.hour < close_hours))
        | ((ny.dayofweek == 6) & (ny.hour >= 18))
    )
    grid = times[keep]
    for cutoff, regular in (
        ("2026-09-07T18:30:00Z", "2026-09-07T20:00:00Z"),
        ("2026-11-26T19:30:00Z", "2026-11-26T21:00:00Z"),
        ("2026-11-27T19:45:00Z", "2026-11-27T21:00:00Z"),
    ):
        grid = grid[~((grid >= pd.Timestamp(cutoff)) & (grid < pd.Timestamp(regular)))]
    if timeframe == "H1":
        return grid.floor("h").unique()
    if timeframe == "M15":
        return grid
    raise ValueError("unsupported qualified timeframe")


def validate_historical_coverage(index: pd.DatetimeIndex, timeframe: str) -> None:
    """Reject extra or missing candles in the bounded historical intersection."""
    if index.empty:
        return
    expected = qualified_grid(timeframe)
    expected = expected[(expected >= index[0]) & (expected <= index[-1])]
    actual = index[(index >= START) & (index < END)]
    if not expected.equals(actual):
        raise DataValidationError(
            f"{timeframe}: qualified historical calendar mismatch"
        )


@lru_cache(maxsize=2)
def qualified_pairs(timeframe: str) -> frozenset[tuple[pd.Timestamp, pd.Timestamp]]:
    grid = qualified_grid(timeframe)
    return frozenset(zip(grid[:-1], grid[1:], strict=True))


def is_qualified_xau_historical_gap(previous: Candle, current: Candle) -> bool:
    if previous.symbol.upper() != "XAUUSD" or current.symbol.upper() != "XAUUSD":
        return False
    interval = timeframe_interval(previous.timeframe)
    if interval == timedelta(hours=1):
        timeframe = "H1"
    elif interval == timedelta(minutes=15):
        timeframe = "M15"
    else:
        return False
    return (
        pd.Timestamp(previous.open_time),
        pd.Timestamp(current.open_time),
    ) in qualified_pairs(timeframe)
