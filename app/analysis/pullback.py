"""Pullback detection and momentum confirmation for M15 execution."""

import numpy as np
import pandas as pd

from app.analysis.indicators import IndicatorConfig
from app.analysis.market_structure import MarketStructure


def detect_m15_pullback(
    m15_indicators: pd.DataFrame,
    structure: MarketStructure,
    config: IndicatorConfig | None = None,
) -> bool:
    """Detect whether price has pulled back to EMA50 or a key structural level.

    For BULLISH trend:
      - Price tests or approaches EMA50 from above (within 1.0 ATR).
      - OR price tests confirmed swing support within 1.0 ATR.
    For BEARISH trend:
      - Price tests or approaches EMA50 from below (within 1.0 ATR).
      - OR price tests confirmed swing resistance within 1.0 ATR.
    """
    if len(m15_indicators) < 2:
        return False

    cfg = config or IndicatorConfig()
    ema_col = f"ema_{cfg.ema_fast}"
    atr_col = f"atr_{cfg.atr_period}"

    if ema_col not in m15_indicators.columns or atr_col not in m15_indicators.columns:
        return False

    close = m15_indicators["close"].iloc[-1]
    low = m15_indicators["low"].iloc[-1]
    high = m15_indicators["high"].iloc[-1]
    ema_val = m15_indicators[ema_col].iloc[-1]
    atr_val = m15_indicators[atr_col].iloc[-1]

    if (
        pd.isna(close)
        or pd.isna(low)
        or pd.isna(high)
        or pd.isna(ema_val)
        or pd.isna(atr_val)
        or atr_val <= 0
    ):
        return False

    tolerance = float(atr_val)

    if structure.trend == "BULLISH":
        # Price pulled back towards EMA50: low penetrated or came within tolerance of EMA50,
        # but close is not collapsed far below EMA50
        near_ema = (low <= ema_val + 0.5 * tolerance) and (close >= ema_val - tolerance)
        near_support = False
        if structure.support is not None:
            near_support = abs(close - structure.support) <= tolerance

        return bool(near_ema or near_support)

    if structure.trend == "BEARISH":
        # Price pulled back towards EMA50: high penetrated or came within tolerance of EMA50,
        # but close is not collapsed far above EMA50
        near_ema = (high >= ema_val - 0.5 * tolerance) and (close <= ema_val + tolerance)
        near_resistance = False
        if structure.resistance is not None:
            near_resistance = abs(close - structure.resistance) <= tolerance

        return bool(near_ema or near_resistance)

    return False


def detect_bullish_confirmation(
    m15_indicators: pd.DataFrame,
    config: IndicatorConfig | None = None,
) -> bool:
    """Detect bullish entry confirmation on the latest completed candle.

    Requires:
      - RSI > 40 (not in oversold collapse)
      - MACD histogram turning upward (current > previous)
      - Close >= EMA50 (bullish price rejection or hold of EMA)
    """
    if len(m15_indicators) < 2:
        return False

    cfg = config or IndicatorConfig()
    ema_col = f"ema_{cfg.ema_fast}"
    rsi_col = f"rsi_{cfg.rsi_period}"
    macd_hist_col = "macd_histogram"

    required = {ema_col, rsi_col, macd_hist_col, "close"}
    if not required.issubset(m15_indicators.columns):
        return False

    close = m15_indicators["close"].iloc[-1]
    ema_val = m15_indicators[ema_col].iloc[-1]
    rsi_val = m15_indicators[rsi_col].iloc[-1]
    macd_hist_curr = m15_indicators[macd_hist_col].iloc[-1]
    macd_hist_prev = m15_indicators[macd_hist_col].iloc[-2]

    if (
        pd.isna(close)
        or pd.isna(ema_val)
        or pd.isna(rsi_val)
        or pd.isna(macd_hist_curr)
        or pd.isna(macd_hist_prev)
    ):
        return False

    return bool(
        rsi_val > 40.0
        and macd_hist_curr > macd_hist_prev
        and close >= ema_val
    )


def detect_bearish_confirmation(
    m15_indicators: pd.DataFrame,
    config: IndicatorConfig | None = None,
) -> bool:
    """Detect bearish entry confirmation on the latest completed candle.

    Requires:
      - RSI < 60 (not in overbought runaway)
      - MACD histogram turning downward (current < previous)
      - Close <= EMA50 (bearish price rejection or hold below EMA)
    """
    if len(m15_indicators) < 2:
        return False

    cfg = config or IndicatorConfig()
    ema_col = f"ema_{cfg.ema_fast}"
    rsi_col = f"rsi_{cfg.rsi_period}"
    macd_hist_col = "macd_histogram"

    required = {ema_col, rsi_col, macd_hist_col, "close"}
    if not required.issubset(m15_indicators.columns):
        return False

    close = m15_indicators["close"].iloc[-1]
    ema_val = m15_indicators[ema_col].iloc[-1]
    rsi_val = m15_indicators[rsi_col].iloc[-1]
    macd_hist_curr = m15_indicators[macd_hist_col].iloc[-1]
    macd_hist_prev = m15_indicators[macd_hist_col].iloc[-2]

    if (
        pd.isna(close)
        or pd.isna(ema_val)
        or pd.isna(rsi_val)
        or pd.isna(macd_hist_curr)
        or pd.isna(macd_hist_prev)
    ):
        return False

    return bool(
        rsi_val < 60.0
        and macd_hist_curr < macd_hist_prev
        and close <= ema_val
    )
