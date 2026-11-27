"""XAU/USD Fundamental Analysis Engine.

Evaluates US macroeconomic releases against forecasts, history, and Federal Reserve
monetary policy expectations to classify directional bias on Gold (XAU/USD).
"""

import logging
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.news.types import (
    EconomicEventItem,
    FedPolicyImpact,
    FundamentalAnalysisResult,
    GoldBias,
)

logger = logging.getLogger(__name__)


class GoldFundamentalAnalyzer:
    """Analyze economic events specifically for Gold (XAU/USD) impact."""

    def analyze_event(
        self,
        event: EconomicEventItem,
        event_id: UUID | None = None,
        now: datetime | None = None,
    ) -> FundamentalAnalysisResult:
        """Evaluate a single economic event and determine its Gold fundamental bias."""
        current_time = now or datetime.now(UTC)
        title_upper = event.title.upper()

        # If data is pending release, neutral bias with scheduled alert
        if event.actual_value is None or event.forecast_value is None:
            return FundamentalAnalysisResult(
                event_id=event_id,
                event_title=event.title,
                analyzed_at=current_time,
                gold_bias=GoldBias.NEUTRAL,
                fundamental_score=0,
                confidence_score=50,
                fed_policy_impact=FedPolicyImpact.NEUTRAL,
                surprise_magnitude=Decimal("0"),
                narrative=(
                    f"Upcoming {event.title}. Actual data pending; "
                    "macro bias currently neutral."
                ),
                metadata={"status": "PENDING_RELEASE"},
            )

        actual = event.actual_value
        forecast = event.forecast_value
        previous = event.previous_value
        diff = actual - forecast

        # Calculate surprise percentage relative to forecast/scale
        denominator = abs(forecast) if forecast != Decimal("0") else Decimal("1")
        surprise_pct = (diff / denominator) * Decimal("100")

        # Determine if this indicator is an Inflation / Labor / Growth / Rate indicator
        is_inflation = any(k in title_upper for k in ("CPI", "PCE", "INFLATION", "PPI"))
        is_labor = any(
            k in title_upper
            for k in ("PAYROLL", "NFP", "JOBLESS", "EMPLOYMENT", "UNEMPLOYMENT")
        )
        is_rate = any(k in title_upper for k in ("INTEREST RATE", "FOMC", "FUNDS RATE"))
        is_growth = any(k in title_upper for k in ("GDP", "RETAIL SALES", "PMI", "ISM"))

        fed_impact = FedPolicyImpact.NEUTRAL
        gold_bias = GoldBias.NEUTRAL
        score = 0
        confidence = 70
        narrative = ""

        # Logic:
        # In general for US economic data:
        # Stronger US data -> Hawkish Fed / Stronger USD -> BEARISH GOLD (negative)
        # Weaker US data -> Dovish Fed / Weaker USD -> BULLISH GOLD (positive)
        # Exception: Higher unemployment = WEAK labor -> Dovish Fed -> BULLISH GOLD

        if is_rate:
            if actual > forecast:
                fed_impact = FedPolicyImpact.HAWKISH
                gold_bias = GoldBias.BEARISH
                score = -85
                confidence = 95
                narrative = (
                    "Hawkish Fed rate decision above forecast. Direct upward pressure "
                    "on yields and USD; strongly bearish for Gold."
                )
            elif actual < forecast:
                fed_impact = FedPolicyImpact.DOVISH
                gold_bias = GoldBias.BULLISH
                score = 85
                confidence = 95
                narrative = (
                    "Dovish Fed rate decision/cut below forecast. Lower opportunity "
                    "cost of holding Gold; strongly bullish for Gold."
                )
            else:
                fed_impact = FedPolicyImpact.NEUTRAL
                gold_bias = GoldBias.NEUTRAL
                score = 0
                confidence = 80
                narrative = (
                    "Fed rate decision in line with expectations. Market priced in "
                    "outcome; focus shifts to FOMC press conference."
                )

        elif is_inflation:
            if diff > Decimal("0.1"):
                fed_impact = FedPolicyImpact.HAWKISH
                gold_bias = GoldBias.BEARISH
                score = -75
                confidence = 90
                narrative = (
                    f"US Inflation ({event.title}) printed hot at {actual} vs "
                    f"{forecast} forecast. Reinforces higher-for-longer Fed policy, "
                    "boosting USD and weighing heavily on Gold."
                )
            elif diff < Decimal("-0.1"):
                fed_impact = FedPolicyImpact.DOVISH
                gold_bias = GoldBias.BULLISH
                score = 75
                confidence = 90
                narrative = (
                    f"US Inflation ({event.title}) cooled to {actual} vs {forecast} "
                    "forecast. Decreases pressure on Fed, weighing on real yields "
                    "and boosting Gold."
                )
            else:
                fed_impact = FedPolicyImpact.NEUTRAL
                gold_bias = GoldBias.NEUTRAL
                score = 0
                confidence = 75
                narrative = (
                    f"US Inflation ({event.title}) released in line with expectations "
                    f"at {actual}. Impact already largely priced in."
                )

        elif is_labor:
            if "UNEMPLOYMENT" in title_upper:
                # Rising unemployment is DOVISH for Fed, BULLISH for Gold
                if diff > Decimal("0.1"):
                    fed_impact = FedPolicyImpact.DOVISH
                    gold_bias = GoldBias.BULLISH
                    score = 65
                    confidence = 85
                    narrative = (
                        f"US Unemployment Rate increased to {actual}% vs {forecast}% "
                        "forecast. Signs of labor cooling support Fed easing "
                        "expectations; bullish for Gold."
                    )
                elif diff < Decimal("-0.1"):
                    fed_impact = FedPolicyImpact.HAWKISH
                    gold_bias = GoldBias.BEARISH
                    score = -65
                    confidence = 85
                    narrative = (
                        f"US Unemployment Rate dropped to {actual}% vs {forecast}% "
                        "forecast. Tight labor market keeps Fed cautious on rate "
                        "cuts; bearish for Gold."
                    )
                else:
                    fed_impact = FedPolicyImpact.NEUTRAL
                    gold_bias = GoldBias.NEUTRAL
                    score = 0
                    confidence = 75
                    narrative = (
                        f"US Unemployment Rate met consensus at {actual}%. "
                        "Neutral Gold impact."
                    )
            else:
                # NFP / Jobless Claims / Payrolls
                if "JOBLESS" in title_upper:
                    # Higher initial claims = weakening labor -> Bullish Gold
                    if diff > Decimal("10000"):
                        fed_impact = FedPolicyImpact.DOVISH
                        gold_bias = GoldBias.BULLISH
                        score = 45
                        confidence = 75
                        narrative = (
                            f"Initial Jobless Claims rose to {actual} vs {forecast}. "
                            "Macro labor softening supports Gold."
                        )
                    elif diff < Decimal("-10000"):
                        fed_impact = FedPolicyImpact.HAWKISH
                        gold_bias = GoldBias.BEARISH
                        score = -45
                        confidence = 75
                        narrative = (
                            f"Initial Jobless Claims fell to {actual} vs {forecast}. "
                            "Robust labor market supports USD; mild headwind for Gold."
                        )
                    else:
                        fed_impact = FedPolicyImpact.NEUTRAL
                        gold_bias = GoldBias.NEUTRAL
                        score = 0
                        confidence = 70
                        narrative = "Jobless claims in line with trend."
                else:
                    # Non-Farm Payrolls
                    if diff > Decimal("30000"):
                        fed_impact = FedPolicyImpact.HAWKISH
                        gold_bias = GoldBias.BEARISH
                        score = -70
                        confidence = 90
                        narrative = (
                            f"US Non-Farm Payrolls surged to {actual} vs {forecast} "
                            "forecast. Solid employment growth reduces Fed cut odds, "
                            "driving USD higher and pressuring Gold."
                        )
                    elif diff < Decimal("-30000"):
                        fed_impact = FedPolicyImpact.DOVISH
                        gold_bias = GoldBias.BULLISH
                        score = 70
                        confidence = 90
                        narrative = (
                            f"US Non-Farm Payrolls missed at {actual} vs {forecast} "
                            "forecast. Significant labor slowdown accelerates Fed "
                            "easing expectations; bullish for Gold."
                        )
                    else:
                        fed_impact = FedPolicyImpact.NEUTRAL
                        gold_bias = GoldBias.NEUTRAL
                        score = 0
                        confidence = 75
                        narrative = (
                            f"US Non-Farm Payrolls near forecast "
                            f"({actual} vs {forecast}). Neutral Gold reaction."
                        )

        elif is_growth:
            # GDP, Retail Sales, ISM
            if surprise_pct > Decimal("15"):
                fed_impact = FedPolicyImpact.HAWKISH
                gold_bias = GoldBias.BEARISH
                score = -45
                confidence = 80
                narrative = (
                    f"US Economic Activity ({event.title}) beat expectations at "
                    f"{actual} vs {forecast}. Resilient US growth strengthens DXY; "
                    "bearish Gold bias."
                )
            elif surprise_pct < Decimal("-15"):
                fed_impact = FedPolicyImpact.DOVISH
                gold_bias = GoldBias.BULLISH
                score = 45
                confidence = 80
                narrative = (
                    f"US Economic Activity ({event.title}) lagged consensus at "
                    f"{actual} vs {forecast}. Slower growth curbs yield upside; "
                    "supportive for Gold."
                )
            else:
                fed_impact = FedPolicyImpact.NEUTRAL
                gold_bias = GoldBias.NEUTRAL
                score = 0
                confidence = 70
                narrative = (
                    f"{event.title} aligned with market consensus. "
                    "Neutral directional impulse for Gold."
                )

        else:
            # Generic event
            if diff > Decimal("0"):
                gold_bias = GoldBias.BEARISH
                score = -20
                fed_impact = FedPolicyImpact.HAWKISH
                narrative = (
                    f"{event.title} printed higher than expected. "
                    "Mildly bullish USD / bearish Gold."
                )
            elif diff < Decimal("0"):
                gold_bias = GoldBias.BULLISH
                score = 20
                fed_impact = FedPolicyImpact.DOVISH
                narrative = (
                    f"{event.title} printed lower than expected. "
                    "Mildly bearish USD / bullish Gold."
                )
            else:
                gold_bias = GoldBias.NEUTRAL
                score = 0
                narrative = f"{event.title} in line with forecast."

        # High Uncertainty if revisions contradict current print or surprise is mixed
        if previous is not None and forecast is not None:
            # If actual beat forecast but was lower than previous by large margin
            if (actual > forecast and actual < previous * Decimal("0.85")) or (
                actual < forecast and actual > previous * Decimal("1.15")
            ):
                gold_bias = GoldBias.HIGH_UNCERTAINTY
                confidence = 55
                narrative += (
                    " High uncertainty due to conflicting trend "
                    "relative to previous historical data."
                )

        return FundamentalAnalysisResult(
            event_id=event_id,
            event_title=event.title,
            analyzed_at=current_time,
            gold_bias=gold_bias,
            fundamental_score=max(-100, min(100, score)),
            confidence_score=confidence,
            fed_policy_impact=fed_impact,
            surprise_magnitude=diff,
            narrative=narrative,
            metadata={
                "actual": str(actual),
                "forecast": str(forecast),
                "previous": str(previous) if previous else None,
                "surprise_pct": str(round(surprise_pct, 2)),
            },
        )

    def calculate_aggregate_sentiment(
        self,
        recent_analyses: list[FundamentalAnalysisResult],
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Aggregate recent individual event analyses into overall Gold sentiment."""
        current_time = now or datetime.now(UTC)
        if not recent_analyses:
            return {
                "calculated_at": current_time,
                "current_bias": GoldBias.NEUTRAL.value,
                "net_score": 0,
                "regime": "NEUTRAL_MACRO",
                "metadata": {"active_analyses_count": 0},
            }

        total_weight = 0
        weighted_score = 0
        uncertainty_count = 0

        for item in recent_analyses:
            weight = item.confidence_score
            total_weight += weight
            weighted_score += item.fundamental_score * weight
            if item.gold_bias == GoldBias.HIGH_UNCERTAINTY:
                uncertainty_count += 1

        net_score = int(weighted_score / total_weight) if total_weight > 0 else 0

        if uncertainty_count >= len(recent_analyses) / 2 and len(recent_analyses) > 1:
            current_bias = GoldBias.HIGH_UNCERTAINTY
            regime = "HIGH_MACRO_UNCERTAINTY"
        elif net_score >= 30:
            current_bias = GoldBias.BULLISH
            regime = "DOVISH_EASING_REGIME"
        elif net_score <= -30:
            current_bias = GoldBias.BEARISH
            regime = "HAWKISH_TIGHTENING_REGIME"
        else:
            current_bias = GoldBias.NEUTRAL
            regime = "BALANCED_MACRO_REGIME"

        return {
            "calculated_at": current_time,
            "current_bias": current_bias.value,
            "net_score": max(-100, min(100, net_score)),
            "regime": regime,
            "metadata": {
                "active_analyses_count": len(recent_analyses),
                "uncertainty_count": uncertainty_count,
            },
        }
