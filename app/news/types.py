"""Types and data structures for the XAU/USD Economic News & Fundamental Analysis module."""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any
from uuid import UUID


class ImpactLevel(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    NON_ECONOMIC = "NON_ECONOMIC"


class GoldBias(str, Enum):
    BULLISH = "BULLISH GOLD"
    BEARISH = "BEARISH GOLD"
    NEUTRAL = "NEUTRAL GOLD"
    HIGH_UNCERTAINTY = "HIGH UNCERTAINTY"


class FedPolicyImpact(str, Enum):
    HAWKISH = "HAWKISH"
    DOVISH = "DOVISH"
    NEUTRAL = "NEUTRAL"
    UNCERTAIN = "UNCERTAIN"


class AlignmentStatus(str, Enum):
    ALIGNED = "ALIGNED"
    DIVERGENT = "DIVERGENT"
    NEUTRAL_NEWS = "NEUTRAL_NEWS"
    BLOCKED_BY_NEWS = "BLOCKED_BY_NEWS"


@dataclass(frozen=True, slots=True)
class EconomicEventItem:
    """Standardized economic calendar event."""

    event_key: str
    title: str
    scheduled_at: datetime
    impact_level: ImpactLevel
    country: str = "USD"
    currency: str = "USD"
    previous_value: Decimal | None = None
    previous_raw: str | None = None
    forecast_value: Decimal | None = None
    forecast_raw: str | None = None
    actual_value: Decimal | None = None
    actual_raw: str | None = None
    status: str = "SCHEDULED"
    source: str = "FOREX_FACTORY"
    raw_payload: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class FundamentalAnalysisResult:
    """Evaluated macroeconomic impact on Gold."""

    event_id: UUID | None
    event_title: str
    analyzed_at: datetime
    gold_bias: GoldBias
    fundamental_score: int  # -100 (Extremely Bearish Gold) to +100 (Extremely Bullish Gold)
    confidence_score: int  # 0 to 100
    fed_policy_impact: FedPolicyImpact
    surprise_magnitude: Decimal | None
    narrative: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class NewsRiskAssessment:
    """Decision on whether trading is permitted around macroeconomic news."""

    risk_score: int  # 0 (Completely safe) to 100 (Severe risk / Active Blackout)
    is_blackout: bool
    can_trade: bool
    active_event_title: str | None = None
    active_event_impact: ImpactLevel | None = None
    minutes_to_event: float | None = None
    minutes_since_event: float | None = None
    stabilization_required: bool = False
    reasons: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True, slots=True)
class TriFactorScoreResult:
    """Combined evaluation of Technical, Fundamental, and News Risk scores."""

    technical_score: int  # 0 to 100
    fundamental_score: int  # -100 to +100
    news_risk_score: int  # 0 to 100
    combined_score: int  # 0 to 100
    alignment_status: AlignmentStatus
    decision_override: str  # "PASSED", "PENALIZED", "BLOCKED"
    final_decision: str  # "BUY", "SELL", "NO_TRADE"
    reasons: tuple[str, ...] = field(default_factory=tuple)
