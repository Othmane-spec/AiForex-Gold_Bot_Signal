"""H1 and M15 analysis composition."""

from dataclasses import dataclass

import pandas as pd

from app.analysis.indicators import IndicatorConfig, calculate_indicators
from app.analysis.market_structure import MarketStructure, analyze_structure


@dataclass(frozen=True, slots=True)
class MultiTimeframeAnalysis:
    """Deterministic summary used by later strategy components."""

    h1: MarketStructure
    m15: MarketStructure
    h1_indicators: pd.DataFrame
    m15_indicators: pd.DataFrame


def analyze_multi_timeframe(
    h1: pd.DataFrame,
    m15: pd.DataFrame,
    config: IndicatorConfig | None = None,
    *,
    h1_ema200_history: pd.Series | None = None,
    m15_ema200_history: pd.Series | None = None,
) -> MultiTimeframeAnalysis:
    """Calculate independent H1 and M15 contexts from completed candles."""
    h1_indicators = calculate_indicators(h1, config, ema200_history=h1_ema200_history)
    m15_indicators = calculate_indicators(
        m15, config, ema200_history=m15_ema200_history
    )
    return MultiTimeframeAnalysis(
        h1=analyze_structure(h1_indicators),
        m15=analyze_structure(m15_indicators),
        h1_indicators=h1_indicators,
        m15_indicators=m15_indicators,
    )
