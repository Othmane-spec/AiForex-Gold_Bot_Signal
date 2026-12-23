"""Objective signal confidence and confluence scoring engine (0-100)."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from app.analysis.ta_engine import MarketAnalysis


@dataclass(frozen=True, slots=True)
class ConfluenceScore:
    """Detailed confluence breakdown and composite score."""

    total_score: int
    quality_grade: str  # "HIGH_QUALITY", "ACCEPTABLE", "REJECT"
    h1_trend_score: int
    m15_confirmation_score: int
    strategy_conditions_score: int
    structure_score: int
    volatility_score: int
    risk_reward_score: int
    spread_score: int
    details: tuple[str, ...]


class ConfluenceEngine:
    """Calculate an objective, rule-based confluence score for trade candidates."""

    HIGH_QUALITY_THRESHOLD: Final[int] = 80
    ACCEPTABLE_THRESHOLD: Final[int] = 65

    def evaluate(
        self,
        direction: str,
        strategy_name: str,
        market_analysis: MarketAnalysis,
        risk_reward: Decimal,
        strategy_specific_aligned: bool = True,
        *,
        spread: Decimal | None = None,
    ) -> ConfluenceScore:
        """Score candidate setup on 7 objective components."""
        details: list[str] = []

        # 1. H1 Trend Alignment (max 20 pts) — structure + EMA50/200 when available
        h1_score = 0
        h1_trend = market_analysis.h1_structure.trend
        h1_regime = market_analysis.h1_regime.regime
        h1_ind = market_analysis.h1_indicators
        h1_ema_aligned = False
        if (
            "ema_50" in h1_ind.columns
            and "ema_200" in h1_ind.columns
            and not h1_ind.empty
        ):
            h1_ema50 = float(h1_ind["ema_50"].iloc[-1])
            h1_ema200 = float(h1_ind["ema_200"].iloc[-1])
            h1_close = float(h1_ind["close"].iloc[-1])
            h1_ema_aligned = (
                (h1_ema50 > h1_ema200 and h1_close > h1_ema200)
                if direction == "BUY"
                else (h1_ema50 < h1_ema200 and h1_close < h1_ema200)
            )

        if direction == "BUY":
            if h1_regime == "BULLISH_TREND" and h1_trend == "BULLISH":
                h1_score = 20
                details.append("H1 trend and regime strongly bullish (+20)")
            elif h1_ema_aligned and h1_regime != "BEARISH_TREND":
                h1_score = 16
                details.append("H1 EMA50/200 trend bullish (+16)")
            elif h1_trend == "BULLISH":
                h1_score = 14
                details.append("H1 structure bullish (+14)")
            elif h1_regime == "RANGING":
                h1_score = 8
                details.append("H1 ranging environment (+8)")
            elif strategy_name == "LIQUIDITY_SWEEP_MSS":
                # Counter-trend reversal after sweep — partially aligned
                h1_score = 10
                details.append("H1 counter-trend but sweep reversal valid (+10)")
            else:
                h1_score = 0
                details.append("H1 counter-trend (0)")
        elif direction == "SELL":
            if h1_regime == "BEARISH_TREND" and h1_trend == "BEARISH":
                h1_score = 20
                details.append("H1 trend and regime strongly bearish (+20)")
            elif h1_ema_aligned and h1_regime != "BULLISH_TREND":
                h1_score = 16
                details.append("H1 EMA50/200 trend bearish (+16)")
            elif h1_trend == "BEARISH":
                h1_score = 14
                details.append("H1 structure bearish (+14)")
            elif h1_regime == "RANGING":
                h1_score = 8
                details.append("H1 ranging environment (+8)")
            elif strategy_name == "LIQUIDITY_SWEEP_MSS":
                # Counter-trend reversal after sweep — partially aligned
                h1_score = 10
                details.append("H1 counter-trend but sweep reversal valid (+10)")
            else:
                h1_score = 0
                details.append("H1 counter-trend (0)")

        # 2. M15 Entry Confirmation (max 20 pts)
        m15_score = 0
        m15_ind = market_analysis.m15_indicators
        rsi_val = float(m15_ind["rsi_14"].iloc[-1]) if "rsi_14" in m15_ind else 50.0
        macd_hist = (
            float(m15_ind["macd_histogram"].iloc[-1])
            if "macd_histogram" in m15_ind
            else 0.0
        )

        if direction == "BUY":
            if rsi_val >= 45.0 and macd_hist >= 0:
                m15_score = 20
                details.append("M15 RSI and MACD bullish confirmation (+20)")
            elif rsi_val >= 40.0:
                m15_score = 12
                details.append("M15 RSI above oversold (+12)")
        elif direction == "SELL":
            if rsi_val <= 55.0 and macd_hist <= 0:
                m15_score = 20
                details.append("M15 RSI and MACD bearish confirmation (+20)")
            elif rsi_val <= 60.0:
                m15_score = 12
                details.append("M15 RSI below overbought (+12)")

        # 3. Strategy-specific conditions (max 20 pts)
        strat_score = 20 if strategy_specific_aligned else 5
        if strategy_specific_aligned:
            details.append(f"Strategy {strategy_name} conditions fully met (+20)")
        else:
            details.append(f"Strategy {strategy_name} conditions partially met (+5)")

        # 4. Market Structure & SMC Alignment (max 15 pts)
        struct_score = 0
        if direction == "BUY":
            if (
                market_analysis.m15_structure.bos == "BULLISH"
                or market_analysis.m15_structure.choch == "BULLISH"
            ):
                struct_score = 15
                details.append("Bullish BOS / CHoCH confirmation (+15)")
            elif market_analysis.m15_structure.trend == "BULLISH":
                struct_score = 10
                details.append("M15 bullish structure (+10)")
            else:
                struct_score = 5
        elif direction == "SELL":
            if (
                market_analysis.m15_structure.bos == "BEARISH"
                or market_analysis.m15_structure.choch == "BEARISH"
            ):
                struct_score = 15
                details.append("Bearish BOS / CHoCH confirmation (+15)")
            elif market_analysis.m15_structure.trend == "BEARISH":
                struct_score = 10
                details.append("M15 bearish structure (+10)")
            else:
                struct_score = 5

        # 5. Volatility Conditions (max 10 pts)
        vol_score = 0
        m15_vol = market_analysis.m15_regime.volatility
        if m15_vol.state == "NORMAL":
            vol_score = 10
            details.append("Optimal volatility conditions (+10)")
        elif m15_vol.state == "LOW_VOLATILITY":
            vol_score = 5
            details.append("Low volatility / compression (+5)")
        else:
            vol_score = 2
            details.append("Elevated volatility (+2)")

        # 6. Risk / Reward Ratio (max 10 pts)
        rr_score = 0
        if risk_reward >= Decimal("3.0"):
            rr_score = 10
            details.append(f"Superior Risk/Reward {risk_reward:.1f}:1 (+10)")
        elif risk_reward >= Decimal("2.5"):
            rr_score = 8
            details.append(f"Strong Risk/Reward {risk_reward:.1f}:1 (+8)")
        elif risk_reward >= Decimal("2.0"):
            rr_score = 6
            details.append(f"Acceptable Risk/Reward {risk_reward:.1f}:1 (+6)")
        else:
            rr_score = 0
            details.append(f"Suboptimal Risk/Reward {risk_reward:.1f}:1 (+0)")

        # 7. Spread / ATR Conditions (max 5 pts) — measured, never free
        effective_spread = (
            spread if spread is not None else market_analysis.current_spread
        )
        m15_atr = market_analysis.m15_regime.volatility.atr
        if effective_spread is not None and m15_atr > 0:
            spread_ratio = float(effective_spread) / m15_atr
            if spread_ratio <= 0.05:
                spread_score = 5
                details.append(f"Tight spread ({spread_ratio:.2%} of ATR) (+5)")
            elif spread_ratio <= 0.10:
                spread_score = 3
                details.append(f"Moderate spread ({spread_ratio:.2%} of ATR) (+3)")
            else:
                spread_score = 0
                details.append(f"Wide spread ({spread_ratio:.2%} of ATR) (+0)")
        else:
            spread_score = 0
            details.append("Spread/ATR data unavailable (+0)")

        total = (
            h1_score
            + m15_score
            + strat_score
            + struct_score
            + vol_score
            + rr_score
            + spread_score
        )
        total = min(100, max(0, total))

        if total >= self.HIGH_QUALITY_THRESHOLD:
            grade = "HIGH_QUALITY"
        elif total >= self.ACCEPTABLE_THRESHOLD:
            grade = "ACCEPTABLE"
        else:
            grade = "REJECT"

        return ConfluenceScore(
            total_score=total,
            quality_grade=grade,
            h1_trend_score=h1_score,
            m15_confirmation_score=m15_score,
            strategy_conditions_score=strat_score,
            structure_score=struct_score,
            volatility_score=vol_score,
            risk_reward_score=rr_score,
            spread_score=spread_score,
            details=tuple(details),
        )
