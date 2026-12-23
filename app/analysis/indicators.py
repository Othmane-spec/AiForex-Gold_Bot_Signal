"""Deterministic technical indicators without look-ahead calculations."""

from dataclasses import dataclass
from typing import Final

import numpy as np
import pandas as pd

REQUIRED_COLUMNS: Final = frozenset({"open", "high", "low", "close"})
EMA200_WARMUP_BARS: Final = 1250
STRUCTURAL_WINDOW_BARS: Final = 250


@dataclass(frozen=True, slots=True)
class IndicatorConfig:
    """Versioned production parameters for deterministic indicators."""

    version: str = "1.0.0"
    ema_pullback: int = 20
    ema_fast: int = 50
    ema_slow: int = 200
    rsi_period: int = 14
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    atr_period: int = 14
    adx_period: int = 14
    bollinger_period: int = 20
    bollinger_deviations: float = 2.0

    def validate(self) -> None:
        """Reject invalid or ambiguous production parameters."""
        if not self.version.strip():
            raise ValueError("indicator configuration version must not be empty")
        if (
            min(
                self.ema_pullback,
                self.ema_fast,
                self.ema_slow,
                self.rsi_period,
                self.macd_fast,
                self.macd_slow,
                self.macd_signal,
                self.atr_period,
                self.adx_period,
                self.bollinger_period,
            )
            <= 0
        ):
            raise ValueError("indicator periods must be positive")
        if (
            self.ema_pullback >= self.ema_fast
            or self.ema_fast >= self.ema_slow
            or self.macd_fast >= self.macd_slow
        ):
            raise ValueError("fast indicator periods must be below slow periods")
        if self.bollinger_deviations <= 0:
            raise ValueError("bollinger deviations must be positive")


def _validate_ohlc(data: pd.DataFrame, minimum_rows: int) -> None:
    """Validate the input shape before calculating indicators."""
    missing = REQUIRED_COLUMNS.difference(data.columns)
    if missing:
        raise ValueError(f"missing OHLC columns: {sorted(missing)}")
    if len(data) < minimum_rows:
        raise ValueError(f"at least {minimum_rows} rows are required")
    if not isinstance(data.index, pd.DatetimeIndex):
        raise ValueError("input index must contain candle timestamps")
    if data.index.tz is None or str(data.index.tz) != "UTC":
        raise ValueError("input timestamps must use UTC")
    if not data.index.is_monotonic_increasing:
        raise ValueError("input rows must be sorted in ascending time order")
    if data.index.has_duplicates:
        raise ValueError("input rows must not contain duplicate timestamps")
    if "is_complete" in data and not bool(data["is_complete"].all()):
        raise ValueError("incomplete candles cannot be analyzed")


def ema(close: pd.Series, period: int) -> pd.Series:
    """Calculate an EMA using only current and prior observations."""
    if period <= 0:
        raise ValueError("period must be positive")
    return close.ewm(span=period, adjust=False, min_periods=period).mean()


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    """Calculate Wilder RSI with causal exponential smoothing."""
    if period <= 0:
        raise ValueError("period must be positive")
    delta = close.diff()
    gains = delta.clip(lower=0)
    losses = -delta.clip(upper=0)
    average_gain = gains.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    average_loss = losses.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    relative_strength = average_gain / average_loss.replace(0, np.nan)
    result = 100 - (100 / (1 + relative_strength))
    return result.where(average_loss.ne(0), 100.0)


def macd(
    close: pd.Series, fast: int = 12, slow: int = 26, signal: int = 9
) -> pd.DataFrame:
    """Calculate MACD line, signal line, and histogram."""
    if min(fast, slow, signal) <= 0 or fast >= slow:
        raise ValueError("MACD periods must be positive and fast must be below slow")
    macd_line = ema(close, fast) - ema(close, slow)
    signal_line = macd_line.ewm(span=signal, adjust=False, min_periods=signal).mean()
    return pd.DataFrame(
        {
            "macd": macd_line,
            "macd_signal": signal_line,
            "macd_histogram": macd_line - signal_line,
        },
        index=close.index,
    )


def atr(data: pd.DataFrame, period: int = 14) -> pd.Series:
    """Calculate Wilder ATR from true range."""
    _validate_ohlc(data, period + 1)
    previous_close = data["close"].shift(1)
    true_range = pd.concat(
        [
            data["high"] - data["low"],
            (data["high"] - previous_close).abs(),
            (data["low"] - previous_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    return true_range.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()


def adx(data: pd.DataFrame, period: int = 14) -> pd.Series:
    """Calculate Wilder ADX from directional movement."""
    _validate_ohlc(data, period * 2)
    up_move = data["high"].diff()
    down_move = -data["low"].diff()
    positive_dm = up_move.where((up_move > down_move) & (up_move > 0), 0.0)
    negative_dm = down_move.where((down_move > up_move) & (down_move > 0), 0.0)
    true_range = atr(data, period)
    positive_di = (
        100
        * positive_dm.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
        / true_range
    )
    negative_di = (
        100
        * negative_dm.ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
        / true_range
    )
    denominator = (positive_di + negative_di).replace(0, np.nan)
    directional_index = 100 * (positive_di - negative_di).abs() / denominator
    return directional_index.ewm(
        alpha=1 / period, adjust=False, min_periods=period
    ).mean()


def bollinger_bands(
    close: pd.Series, period: int = 20, deviations: float = 2.0
) -> pd.DataFrame:
    """Calculate rolling Bollinger middle, upper, and lower bands."""
    if period <= 0 or deviations <= 0:
        raise ValueError("period and deviations must be positive")
    middle = close.rolling(period, min_periods=period).mean()
    standard_deviation = close.rolling(period, min_periods=period).std(ddof=0)
    return pd.DataFrame(
        {
            "bb_middle": middle,
            "bb_upper": middle + deviations * standard_deviation,
            "bb_lower": middle - deviations * standard_deviation,
        },
        index=close.index,
    )


def calculate_indicators(
    data: pd.DataFrame,
    config: IndicatorConfig | None = None,
    *,
    ema200_history: pd.Series | None = None,
) -> pd.DataFrame:
    """Return all required indicators appended to a validated OHLC frame."""
    parameters = config or IndicatorConfig()
    parameters.validate()
    _validate_ohlc(data, parameters.ema_slow)
    result = data.copy()
    result[f"ema_{parameters.ema_pullback}"] = ema(
        result["close"], parameters.ema_pullback
    )
    result[f"ema_{parameters.ema_fast}"] = ema(result["close"], parameters.ema_fast)
    if ema200_history is not None:
        # The runner passes a validated, causal close series separately. Only
        # EMA200 uses it; all structural and other indicator windows stay intact.
        if parameters.ema_slow != 200 or len(ema200_history) != EMA200_WARMUP_BARS:
            raise ValueError("EMA200 requires exactly 1250 warm-up observations")
        if (
            not isinstance(ema200_history.index, pd.DatetimeIndex)
            or str(ema200_history.index.tz) != "UTC"
            or not ema200_history.index.is_monotonic_increasing
            or ema200_history.index.has_duplicates
            or len(data) != STRUCTURAL_WINDOW_BARS
            or not ema200_history.tail(len(data)).equals(data["close"])
            or not np.isfinite(ema200_history.to_numpy(dtype=float)).all()
            or (ema200_history <= 0).any()
        ):
            raise ValueError("EMA200 history does not match the causal decision window")
        result["ema_200"] = ema(ema200_history, 200).loc[data.index]
    else:
        result[f"ema_{parameters.ema_slow}"] = ema(result["close"], parameters.ema_slow)
    result[f"rsi_{parameters.rsi_period}"] = rsi(result["close"], parameters.rsi_period)
    result = result.join(
        macd(
            result["close"],
            parameters.macd_fast,
            parameters.macd_slow,
            parameters.macd_signal,
        )
    )
    result[f"atr_{parameters.atr_period}"] = atr(result, parameters.atr_period)
    result[f"adx_{parameters.adx_period}"] = adx(result, parameters.adx_period)
    result = result.join(
        bollinger_bands(
            result["close"],
            parameters.bollinger_period,
            parameters.bollinger_deviations,
        )
    )
    result.attrs["indicator_config_version"] = parameters.version
    return result
