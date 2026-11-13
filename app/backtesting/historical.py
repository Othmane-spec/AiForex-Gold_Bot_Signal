"""Adapters from validated market-data candles to backtest frames."""

from collections.abc import Iterable

import pandas as pd

from app.market_data.data_validator import DataValidator
from app.market_data.types import Candle


def candles_to_dataframe(candles: Iterable[Candle]) -> pd.DataFrame:
    """Convert one validated, gap-free candle series to an OHLC dataframe."""
    validated = DataValidator().validate_candles(candles)
    if not validated:
        raise ValueError("backtest requires at least one candle")
    symbols = {(candle.symbol, candle.timeframe) for candle in validated}
    if len(symbols) != 1:
        raise ValueError("backtest candles must contain one symbol and timeframe")
    validated = DataValidator().validate_gaps(validated)
    return pd.DataFrame(
        [
            {
                "open": candle.open,
                "high": candle.high,
                "low": candle.low,
                "close": candle.close,
                "tick_volume": candle.tick_volume,
            }
            for candle in validated
        ],
        index=pd.DatetimeIndex([candle.open_time for candle in validated]),
    )
