"""Technical Analysis Engine and Market Regime Classifier."""

from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Final

import pandas as pd

from app.analysis.indicators import IndicatorConfig, calculate_indicators
from app.analysis.market_structure import MarketStructure, analyze_structure
from app.analysis.smc_detector import (
    EqualLevel,
    FairValueGap,
    detect_equal_highs_lows,
    detect_fair_value_gaps,
)
from app.analysis.sr_detector import (
    ConsolidationZone,
    SupportResistanceZone,
    detect_consolidation_zone,
    detect_sr_zones,
)

VALID_REGIMES: Final = frozenset(
    {
        "BULLISH_TREND",
        "BEARISH_TREND",
        "RANGING",
        "HIGH_VOLATILITY",
        "LOW_VOLATILITY",
        "UNCERTAIN",
    }
)


@dataclass(frozen=True, slots=True)
class VolatilityState:
    """Detailed market volatility evaluation."""

    atr: float
    atr_relative: float  # Current ATR / 50-period average ATR
    bb_bandwidth: float  # (bb_upper - bb_lower) / bb_middle
    state: str  # "NORMAL", "HIGH_VOLATILITY", "LOW_VOLATILITY"


@dataclass(frozen=True, slots=True)
class MarketRegimeClassification:
    """Classified market state with evidence."""

    regime: str
    trend_direction: str  # "BULLISH", "BEARISH", "NEUTRAL"
    trend_strength_adx: float
    volatility: VolatilityState
    evidence: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class MarketAnalysis:
    """Standardized multi-timeframe analytical state delivered to strategies."""

    symbol: str
    h1_regime: MarketRegimeClassification
    m15_regime: MarketRegimeClassification
    h1_structure: MarketStructure
    m15_structure: MarketStructure
    h1_indicators: pd.DataFrame
    m15_indicators: pd.DataFrame
    sr_zones: tuple[SupportResistanceZone, ...]
    consolidation: ConsolidationZone | None
    liquidity_pools: tuple[EqualLevel, ...]
    fair_value_gaps: tuple[FairValueGap, ...]
    current_bid: Decimal
    current_ask: Decimal
    current_spread: Decimal
    generated_at: datetime


class TechnicalAnalysisEngine:
    """Deterministic, causal market analysis and regime classification."""

    def __init__(self, config: IndicatorConfig | None = None) -> None:
        self._config = config or IndicatorConfig()
        self._config.validate()

    def analyze(
        self,
        symbol: str,
        h1_candles: pd.DataFrame,
        m15_candles: pd.DataFrame,
        bid: Decimal,
        ask: Decimal,
        generated_at: datetime | None = None,
        *,
        h1_ema200_history: pd.Series | None = None,
        m15_ema200_history: pd.Series | None = None,
    ) -> MarketAnalysis:
        """Produce a standardized MarketAnalysis without look-ahead calculations."""
        # 1. Compute Indicators
        h1_ind = calculate_indicators(
            h1_candles, self._config, ema200_history=h1_ema200_history
        )
        m15_ind = calculate_indicators(
            m15_candles, self._config, ema200_history=m15_ema200_history
        )

        # 2. Market Structure Analysis
        h1_struct = analyze_structure(h1_candles)
        m15_struct = analyze_structure(m15_candles)

        # 3. Volatility Evaluation
        h1_vol = self._classify_volatility(h1_ind)
        m15_vol = self._classify_volatility(m15_ind)

        # 4. Market Regime Classification
        h1_regime = self._classify_regime(h1_ind, h1_struct, h1_vol)
        m15_regime = self._classify_regime(m15_ind, m15_struct, m15_vol)

        # 5. Support / Resistance Zones and Consolidation
        sr_zones = detect_sr_zones(h1_candles, timeframe="H1")
        consolidation = detect_consolidation_zone(m15_candles)

        # 6. SMC Elements: EQH / EQL and Fair Value Gaps
        atr_val = float(m15_ind[f"atr_{self._config.atr_period}"].iloc[-1])
        eq_levels = detect_equal_highs_lows(m15_candles, atr_value=atr_val)
        fvgs = detect_fair_value_gaps(m15_candles)

        spread = ask - bid

        return MarketAnalysis(
            symbol=symbol,
            h1_regime=h1_regime,
            m15_regime=m15_regime,
            h1_structure=h1_struct,
            m15_structure=m15_struct,
            h1_indicators=h1_ind,
            m15_indicators=m15_ind,
            sr_zones=sr_zones,
            consolidation=consolidation,
            liquidity_pools=eq_levels,
            fair_value_gaps=fvgs,
            current_bid=bid,
            current_ask=ask,
            current_spread=spread,
            generated_at=generated_at or datetime.now(UTC),
        )

    def _classify_volatility(self, indicators: pd.DataFrame) -> VolatilityState:
        """Determine ATR ratio and Bollinger bandwidth volatility state."""
        atr_col = f"atr_{self._config.atr_period}"
        atr_series = indicators[atr_col]
        current_atr = float(atr_series.iloc[-1])

        # Benchmark ATR against rolling 50-period average
        rolling_avg_atr = (
            float(atr_series.rolling(50, min_periods=10).mean().iloc[-1])
            if len(atr_series) >= 10
            else current_atr
        )
        atr_relative = current_atr / rolling_avg_atr if rolling_avg_atr > 0 else 1.0

        # Bollinger Bandwidth
        bb_upper = float(indicators["bb_upper"].iloc[-1])
        bb_lower = float(indicators["bb_lower"].iloc[-1])
        bb_middle = float(indicators["bb_middle"].iloc[-1])
        bb_bandwidth = (bb_upper - bb_lower) / bb_middle if bb_middle > 0 else 0.0

        if atr_relative > 1.75:
            state = "HIGH_VOLATILITY"
        elif atr_relative < 0.65:
            state = "LOW_VOLATILITY"
        else:
            state = "NORMAL"

        return VolatilityState(
            atr=round(current_atr, 5),
            atr_relative=round(atr_relative, 3),
            bb_bandwidth=round(bb_bandwidth, 5),
            state=state,
        )

    def _classify_regime(
        self,
        indicators: pd.DataFrame,
        structure: MarketStructure,
        volatility: VolatilityState,
    ) -> MarketRegimeClassification:
        """Classify regime (BULLISH_TREND, BEARISH_TREND, RANGING, VOLATILITY, etc.)."""
        close = float(indicators["close"].iloc[-1])
        ema_fast = float(indicators[f"ema_{self._config.ema_fast}"].iloc[-1])
        ema_slow = float(indicators[f"ema_{self._config.ema_slow}"].iloc[-1])
        adx_val = float(indicators[f"adx_{self._config.adx_period}"].iloc[-1])

        evidence: list[str] = []

        # Extreme volatility overrides trend
        if volatility.state == "HIGH_VOLATILITY":
            evidence.append(f"ATR expanded to {volatility.atr_relative:.2f}x average")
            return MarketRegimeClassification(
                regime="HIGH_VOLATILITY",
                trend_direction=structure.trend,
                trend_strength_adx=round(adx_val, 2),
                volatility=volatility,
                evidence=tuple(evidence),
            )

        if volatility.state == "LOW_VOLATILITY":
            evidence.append(f"ATR compressed to {volatility.atr_relative:.2f}x average")
            return MarketRegimeClassification(
                regime="LOW_VOLATILITY",
                trend_direction="NEUTRAL",
                trend_strength_adx=round(adx_val, 2),
                volatility=volatility,
                evidence=tuple(evidence),
            )

        # Bullish Trend: EMA fast > slow, Price > EMA slow, ADX > 20, BULLISH structure
        if ema_fast > ema_slow and close > ema_slow and structure.trend == "BULLISH":
            if adx_val >= 20.0:
                evidence.append("EMA50 > EMA200")
                evidence.append("Price above EMA200")
                evidence.append("Bullish swing structure")
                evidence.append(f"ADX strength: {adx_val:.1f}")
                return MarketRegimeClassification(
                    regime="BULLISH_TREND",
                    trend_direction="BULLISH",
                    trend_strength_adx=round(adx_val, 2),
                    volatility=volatility,
                    evidence=tuple(evidence),
                )

        # Bearish Trend: EMA fast < slow, Price < EMA slow, ADX > 20, BEARISH structure
        if ema_fast < ema_slow and close < ema_slow and structure.trend == "BEARISH":
            if adx_val >= 20.0:
                evidence.append("EMA50 < EMA200")
                evidence.append("Price below EMA200")
                evidence.append("Bearish swing structure")
                evidence.append(f"ADX strength: {adx_val:.1f}")
                return MarketRegimeClassification(
                    regime="BEARISH_TREND",
                    trend_direction="BEARISH",
                    trend_strength_adx=round(adx_val, 2),
                    volatility=volatility,
                    evidence=tuple(evidence),
                )

        # Ranging: ADX < 20 or flat structure
        if adx_val < 20.0 or structure.trend == "NEUTRAL":
            evidence.append(f"Low trend strength (ADX {adx_val:.1f} < 20)")
            evidence.append("Horizontal / neutral structure")
            return MarketRegimeClassification(
                regime="RANGING",
                trend_direction="NEUTRAL",
                trend_strength_adx=round(adx_val, 2),
                volatility=volatility,
                evidence=tuple(evidence),
            )

        evidence.append("Conflicting indicators and structure")
        return MarketRegimeClassification(
            regime="UNCERTAIN",
            trend_direction=structure.trend,
            trend_strength_adx=round(adx_val, 2),
            volatility=volatility,
            evidence=tuple(evidence),
        )
