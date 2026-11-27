"""Economic News and Fundamental Analysis module for XAU/USD."""

from app.news.calendar_sync import CalendarSyncManager
from app.news.fundamental_analyzer import GoldFundamentalAnalyzer
from app.news.provider import (
    EconomicNewsProvider,
    FallbackNewsProvider,
    ForexFactoryCalendarProvider,
)
from app.news.risk_manager import NewsRiskConfig, NewsRiskManager
from app.news.types import (
    AlignmentStatus,
    EconomicEventItem,
    FedPolicyImpact,
    FundamentalAnalysisResult,
    GoldBias,
    ImpactLevel,
    NewsRiskAssessment,
    TriFactorScoreResult,
)

__all__ = [
    "AlignmentStatus",
    "CalendarSyncManager",
    "EconomicEventItem",
    "EconomicNewsProvider",
    "FallbackNewsProvider",
    "FedPolicyImpact",
    "ForexFactoryCalendarProvider",
    "FundamentalAnalysisResult",
    "GoldBias",
    "GoldFundamentalAnalyzer",
    "ImpactLevel",
    "NewsRiskAssessment",
    "NewsRiskConfig",
    "NewsRiskManager",
    "TriFactorScoreResult",
]
