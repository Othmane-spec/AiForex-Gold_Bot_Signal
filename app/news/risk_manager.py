"""News Risk Management & Market Stabilization Engine for XAU/USD."""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pandas as pd

from app.news.types import (
    AlignmentStatus,
    EconomicEventItem,
    GoldBias,
    ImpactLevel,
    NewsRiskAssessment,
    TriFactorScoreResult,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class NewsRiskConfig:
    """Configurable blackout and stabilization thresholds."""

    high_impact_pre_minutes: int = 30
    high_impact_post_minutes: int = 30
    medium_impact_pre_minutes: int = 15
    medium_impact_post_minutes: int = 15
    # Extended blackout for top-tier volatility events
    special_events_pre_minutes: int = 45
    special_events_post_minutes: int = 45
    special_keywords: tuple[str, ...] = (
        "CPI",
        "NON-FARM",
        "NFP",
        "FOMC",
        "INTEREST RATE",
    )
    # Stabilization checks
    max_news_spread: Decimal = Decimal("3.5")  # Max spread in points/pips for XAU/USD
    max_atr_ratio: Decimal = Decimal("1.35")  # Max allowed current ATR vs baseline ATR
    max_wick_pips: Decimal = Decimal("25.0")  # Max spike or wick size in last 5 min


class NewsRiskManager:
    """Evaluate economic event blackouts and post-release stabilization conditions."""

    def __init__(self, config: NewsRiskConfig | None = None) -> None:
        self._config = config or NewsRiskConfig()

    def assess_risk(
        self,
        events: Sequence[EconomicEventItem],
        current_time: datetime,
        current_spread: Decimal | None = None,
        m15_df: pd.DataFrame | None = None,
    ) -> NewsRiskAssessment:
        """Determine whether trading is safe or currently restricted due to news."""
        now = current_time if current_time.tzinfo else current_time.replace(tzinfo=UTC)
        reasons: list[str] = []
        is_blackout = False
        risk_score = 0
        active_event_title: str | None = None
        active_event_impact: ImpactLevel | None = None
        min_to_event: float | None = None
        min_since_event: float | None = None
        stabilization_required = False

        # Scan all upcoming and recently released events
        for event in events:
            sched = (
                event.scheduled_at
                if event.scheduled_at.tzinfo
                else event.scheduled_at.replace(tzinfo=UTC)
            )
            title_upper = event.title.upper()
            is_special = any(k in title_upper for k in self._config.special_keywords)

            if event.impact_level == ImpactLevel.HIGH:
                pre_m = (
                    self._config.special_events_pre_minutes
                    if is_special
                    else self._config.high_impact_pre_minutes
                )
                post_m = (
                    self._config.special_events_post_minutes
                    if is_special
                    else self._config.high_impact_post_minutes
                )
                base_risk = 90 if is_special else 80
            elif event.impact_level == ImpactLevel.MEDIUM:
                pre_m = self._config.medium_impact_pre_minutes
                post_m = self._config.medium_impact_post_minutes
                base_risk = 60
            else:
                continue

            window_start = sched - timedelta(minutes=pre_m)
            window_end = sched + timedelta(minutes=post_m)

            # Check if now is within the blackout window
            if window_start <= now <= window_end:
                is_blackout = True
                active_event_title = event.title
                active_event_impact = event.impact_level
                diff_sec = (sched - now).total_seconds()
                if diff_sec >= 0:
                    min_to_event = round(diff_sec / 60.0, 1)
                    reasons.append(
                        f"Upcoming {event.impact_level.value} event '{event.title}' "
                        f"in {min_to_event:.1f}m (blackout active)"
                    )
                else:
                    min_since_event = round(abs(diff_sec) / 60.0, 1)
                    reasons.append(
                        f"Recent {event.impact_level.value} event '{event.title}' "
                        f"released {min_since_event:.1f}m ago (blackout active)"
                    )
                risk_score = max(risk_score, base_risk)

            # Check post-release stabilization window (up to 30 min after blackout)
            stabilization_cutoff = window_end + timedelta(minutes=30)
            if window_end < now <= stabilization_cutoff:
                # Post-blackout period: check market stability before clearing
                is_stable, stab_reasons = self._check_market_stability(
                    current_spread, m15_df
                )
                if not is_stable:
                    is_blackout = True
                    stabilization_required = True
                    active_event_title = event.title
                    active_event_impact = event.impact_level
                    risk_score = max(risk_score, 75)
                    reasons.extend(stab_reasons)

        can_trade = not is_blackout and risk_score < 70
        return NewsRiskAssessment(
            risk_score=min(100, risk_score),
            is_blackout=is_blackout,
            can_trade=can_trade,
            active_event_title=active_event_title,
            active_event_impact=active_event_impact,
            minutes_to_event=min_to_event,
            minutes_since_event=min_since_event,
            stabilization_required=stabilization_required,
            reasons=tuple(reasons),
        )

    def _check_market_stability(
        self,
        current_spread: Decimal | None,
        m15_df: pd.DataFrame | None,
    ) -> tuple[bool, list[str]]:
        """Verify spread and volatility have returned to normal bounds."""
        unstable_reasons: list[str] = []

        if current_spread is not None and current_spread > self._config.max_news_spread:
            max_spread = self._config.max_news_spread
            unstable_reasons.append(
                f"Market spread elevated after news ({current_spread} > {max_spread}); "
                "stabilization hold active"
            )

        if m15_df is not None and len(m15_df) >= 10:
            last_candle = m15_df.iloc[-1]
            high = Decimal(str(last_candle["high"]))
            low = Decimal(str(last_candle["low"]))
            candle_range = high - low
            if candle_range > self._config.max_wick_pips:
                unstable_reasons.append(
                    f"Post-release candle range {candle_range:.2f} exceeds "
                    f"stabilization threshold {self._config.max_wick_pips:.2f}"
                )

        return (len(unstable_reasons) == 0, unstable_reasons)

    def evaluate_tri_factor(
        self,
        technical_score: int,
        technical_decision: str,
        fundamental_bias: GoldBias,
        fundamental_score: int,
        news_risk: NewsRiskAssessment,
    ) -> TriFactorScoreResult:
        """Integrate Technical, Fundamental, and News Risk into a final verdict."""
        reasons: list[str] = []

        # 1. News Risk Gate (Immediate fail-closed)
        if not news_risk.can_trade or news_risk.is_blackout:
            reasons.extend(news_risk.reasons)
            reasons.append("Trading blocked by news risk management")
            return TriFactorScoreResult(
                technical_score=technical_score,
                fundamental_score=fundamental_score,
                news_risk_score=news_risk.risk_score,
                combined_score=0,
                alignment_status=AlignmentStatus.BLOCKED_BY_NEWS,
                decision_override="BLOCKED",
                final_decision="NO_TRADE",
                reasons=tuple(reasons),
            )

        # 2. If technical strategy produced NO_TRADE, news cannot initiate a trade
        if technical_decision not in ("BUY", "SELL"):
            return TriFactorScoreResult(
                technical_score=technical_score,
                fundamental_score=fundamental_score,
                news_risk_score=news_risk.risk_score,
                combined_score=technical_score,
                alignment_status=AlignmentStatus.NEUTRAL_NEWS,
                decision_override="PASSED",
                final_decision="NO_TRADE",
                reasons=("No technical setup active; news cannot initiate trade",),
            )

        # 3. Fundamental alignment vs divergence
        is_bullish_aligned = (
            technical_decision == "BUY" and fundamental_bias == GoldBias.BULLISH
        )
        is_bearish_aligned = (
            technical_decision == "SELL" and fundamental_bias == GoldBias.BEARISH
        )

        is_conflict = (
            technical_decision == "BUY" and fundamental_bias == GoldBias.BEARISH
        ) or (technical_decision == "SELL" and fundamental_bias == GoldBias.BULLISH)

        is_uncertain = fundamental_bias == GoldBias.HIGH_UNCERTAINTY

        if is_bullish_aligned or is_bearish_aligned:
            # High synergy: boost score by 8-10 points (capped at 100)
            combined_score = min(100, technical_score + 10)
            alignment = AlignmentStatus.ALIGNED
            decision_override = "PASSED"
            final_decision = technical_decision
            reasons.append(
                f"Technical setup ({technical_decision}) strongly supported by "
                f"macro Gold fundamental bias ({fundamental_bias.value})"
            )
        elif is_conflict:
            # Macro headwind: penalize score significantly
            combined_score = max(0, technical_score - 25)
            alignment = AlignmentStatus.DIVERGENT
            if combined_score < 70 or abs(fundamental_score) >= 70:
                decision_override = "BLOCKED"
                final_decision = "NO_TRADE"
                reasons.append(
                    f"Technical {technical_decision} rejected due to strong macro "
                    f"conflict ({fundamental_bias.value}, score: {fundamental_score})"
                )
            else:
                decision_override = "PENALIZED"
                final_decision = technical_decision
                reasons.append(
                    f"Technical {technical_decision} penalized due to divergent "
                    f"macro bias ({fundamental_bias.value})"
                )
        elif is_uncertain:
            # Macro uncertainty: penalize slightly, require very strong technicals
            combined_score = max(0, technical_score - 15)
            alignment = AlignmentStatus.DIVERGENT
            if technical_score < 85:
                decision_override = "BLOCKED"
                final_decision = "NO_TRADE"
                reasons.append(
                    "Trade blocked due to high macroeconomic uncertainty; "
                    "technical score below 85 threshold"
                )
            else:
                decision_override = "PENALIZED"
                final_decision = technical_decision
                reasons.append(
                    "High macroeconomic uncertainty detected; "
                    "trade approved with reduced confidence penalty"
                )
        else:
            # Neutral fundamental
            combined_score = technical_score
            alignment = AlignmentStatus.NEUTRAL_NEWS
            decision_override = "PASSED"
            final_decision = technical_decision
            reasons.append(
                "Fundamental context is neutral; "
                "technical setup proceeds without penalty"
            )

        return TriFactorScoreResult(
            technical_score=technical_score,
            fundamental_score=fundamental_score,
            news_risk_score=news_risk.risk_score,
            combined_score=combined_score,
            alignment_status=alignment,
            decision_override=decision_override,
            final_decision=final_decision,
            reasons=tuple(reasons),
        )
