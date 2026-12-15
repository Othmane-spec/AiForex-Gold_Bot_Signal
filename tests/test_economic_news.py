"""Unit tests for XAU/USD Economic News & Fundamental Analysis Module."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import Mock

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database.models.base import Base
from app.news.calendar_sync import CalendarSyncManager
from app.news.fundamental_analyzer import GoldFundamentalAnalyzer
from app.news.provider import (
    parse_numeric_value,
)
from app.news.risk_manager import NewsRiskManager
from app.news.types import (
    AlignmentStatus,
    EconomicEventItem,
    FedPolicyImpact,
    GoldBias,
    ImpactLevel,
    NewsRiskAssessment,
)


def test_calendar_failure_does_not_refresh_successful_empty_feed() -> None:
    now = datetime(2026, 11, 25, 13, 30, tzinfo=UTC)
    provider = Mock()
    provider.fetch_events.side_effect = [OSError("offline"), [], OSError("offline")]
    calendar = CalendarSyncManager(provider=provider)
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    with Session(engine) as session:
        assert calendar.sync(session, now) == 0
        assert not calendar.has_fresh_data(now)
        success_at = now + timedelta(minutes=5)
        assert calendar.sync(session, success_at) == 0
        assert calendar.has_fresh_data(success_at)
        failure_at = success_at + timedelta(minutes=30)
        assert calendar.sync(session, failure_at) == 0
        assert calendar.has_fresh_data(failure_at)
        assert not calendar.has_fresh_data(success_at + timedelta(minutes=61))


def test_parse_numeric_value():
    assert parse_numeric_value("3.1%") == Decimal("3.1")
    assert parse_numeric_value("250K") == Decimal("250000")
    assert parse_numeric_value("1.5M") == Decimal("1500000")
    assert parse_numeric_value("-0.2%") == Decimal("-0.2")
    assert parse_numeric_value(None) is None
    assert parse_numeric_value("invalid") is None


def test_fundamental_analyzer_cpi_hot_is_bearish_gold():
    analyzer = GoldFundamentalAnalyzer()
    now = datetime(2026, 11, 25, 13, 30, tzinfo=UTC)
    event = EconomicEventItem(
        event_key="USD_CPI_20261125",
        title="CPI m/m",
        scheduled_at=now,
        impact_level=ImpactLevel.HIGH,
        actual_value=Decimal("0.5"),
        forecast_value=Decimal("0.2"),
        previous_value=Decimal("0.2"),
    )
    result = analyzer.analyze_event(event, now=now)
    assert result.gold_bias == GoldBias.BEARISH
    assert result.fundamental_score < 0
    assert result.fed_policy_impact == FedPolicyImpact.HAWKISH
    assert "hot" in result.narrative.lower() or "higher" in result.narrative.lower()


def test_fundamental_analyzer_cpi_cool_is_bullish_gold():
    analyzer = GoldFundamentalAnalyzer()
    now = datetime(2026, 11, 25, 13, 30, tzinfo=UTC)
    event = EconomicEventItem(
        event_key="USD_CPI_20261125",
        title="CPI m/m",
        scheduled_at=now,
        impact_level=ImpactLevel.HIGH,
        actual_value=Decimal("0.1"),
        forecast_value=Decimal("0.3"),
        previous_value=Decimal("0.3"),
    )
    result = analyzer.analyze_event(event, now=now)
    assert result.gold_bias == GoldBias.BULLISH
    assert result.fundamental_score > 0
    assert result.fed_policy_impact == FedPolicyImpact.DOVISH


def test_fundamental_analyzer_unemployment_higher_is_bullish_gold():
    analyzer = GoldFundamentalAnalyzer()
    now = datetime(2026, 11, 25, 13, 30, tzinfo=UTC)
    event = EconomicEventItem(
        event_key="USD_UNEMP_20261125",
        title="Unemployment Rate",
        scheduled_at=now,
        impact_level=ImpactLevel.HIGH,
        actual_value=Decimal("4.4"),
        forecast_value=Decimal("4.1"),
        previous_value=Decimal("4.1"),
    )
    result = analyzer.analyze_event(event, now=now)
    assert result.gold_bias == GoldBias.BULLISH
    assert result.fundamental_score > 0
    assert result.fed_policy_impact == FedPolicyImpact.DOVISH


def test_fundamental_analyzer_nfp_surge_is_bearish_gold():
    analyzer = GoldFundamentalAnalyzer()
    now = datetime(2026, 11, 25, 13, 30, tzinfo=UTC)
    event = EconomicEventItem(
        event_key="USD_NFP_20261125",
        title="Non-Farm Employment Change",
        scheduled_at=now,
        impact_level=ImpactLevel.HIGH,
        actual_value=Decimal("260000"),
        forecast_value=Decimal("170000"),
        previous_value=Decimal("150000"),
    )
    result = analyzer.analyze_event(event, now=now)
    assert result.gold_bias == GoldBias.BEARISH
    assert result.fundamental_score <= -60
    assert result.fed_policy_impact == FedPolicyImpact.HAWKISH


def test_news_risk_manager_blackout_periods():
    risk_mgr = NewsRiskManager()
    base_time = datetime(2026, 11, 25, 13, 30, tzinfo=UTC)
    cpi_event = EconomicEventItem(
        event_key="USD_CPI_20261125",
        title="CPI m/m",
        scheduled_at=base_time,
        impact_level=ImpactLevel.HIGH,
    )

    # 40 minutes before CPI (Special event has 45 min blackout)
    t_minus_40 = base_time - timedelta(minutes=40)
    assessment = risk_mgr.assess_risk([cpi_event], t_minus_40)
    assert assessment.is_blackout is True
    assert assessment.can_trade is False
    assert assessment.risk_score >= 80

    # 50 minutes before CPI -> Safe
    t_minus_50 = base_time - timedelta(minutes=50)
    assessment_safe = risk_mgr.assess_risk([cpi_event], t_minus_50)
    assert assessment_safe.is_blackout is False
    assert assessment_safe.can_trade is True

    # 20 minutes after CPI -> Inside blackout
    t_plus_20 = base_time + timedelta(minutes=20)
    assessment_after = risk_mgr.assess_risk([cpi_event], t_plus_20)
    assert assessment_after.is_blackout is True
    assert assessment_after.can_trade is False


def test_news_risk_manager_stabilization_hold():
    risk_mgr = NewsRiskManager()
    base_time = datetime(2026, 11, 25, 13, 30, tzinfo=UTC)
    cpi_event = EconomicEventItem(
        event_key="USD_CPI_20261125",
        title="CPI m/m",
        scheduled_at=base_time,
        impact_level=ImpactLevel.HIGH,
    )
    # 55m after release: outside nominal 45m blackout, but spread remains elevated
    t_plus_55 = base_time + timedelta(minutes=55)
    high_spread = Decimal("4.2")  # Threshold is 3.5
    assessment = risk_mgr.assess_risk(
        [cpi_event], t_plus_55, current_spread=high_spread
    )
    assert assessment.is_blackout is True
    assert assessment.stabilization_required is True
    assert assessment.can_trade is False
    assert any("spread elevated" in r for r in assessment.reasons)


def test_tri_factor_scoring_aligned_and_conflicting():
    risk_mgr = NewsRiskManager()
    safe_risk = NewsRiskAssessment(
        risk_score=10,
        is_blackout=False,
        can_trade=True,
    )

    # Technical BUY + Fundamental BULLISH -> Bonus score and PASSED
    aligned = risk_mgr.evaluate_tri_factor(
        technical_score=80,
        technical_decision="BUY",
        fundamental_bias=GoldBias.BULLISH,
        fundamental_score=75,
        news_risk=safe_risk,
    )
    assert aligned.final_decision == "BUY"
    assert aligned.combined_score == 90
    assert aligned.alignment_status == AlignmentStatus.ALIGNED
    assert aligned.decision_override == "PASSED"

    # Technical BUY + Fundamental BEARISH -> Conflict penalty
    conflicted = risk_mgr.evaluate_tri_factor(
        technical_score=80,
        technical_decision="BUY",
        fundamental_bias=GoldBias.BEARISH,
        fundamental_score=-80,
        news_risk=safe_risk,
    )
    assert conflicted.decision_override == "BLOCKED"
    assert conflicted.final_decision == "NO_TRADE"
    assert conflicted.alignment_status == AlignmentStatus.DIVERGENT

    # Blackout active -> Immediate fail-closed
    blackout_risk = NewsRiskAssessment(
        risk_score=90,
        is_blackout=True,
        can_trade=False,
        reasons=("CPI Blackout active",),
    )
    blocked = risk_mgr.evaluate_tri_factor(
        technical_score=95,
        technical_decision="BUY",
        fundamental_bias=GoldBias.BULLISH,
        fundamental_score=85,
        news_risk=blackout_risk,
    )
    assert blocked.final_decision == "NO_TRADE"
    assert blocked.decision_override == "BLOCKED"
    assert blocked.alignment_status == AlignmentStatus.BLOCKED_BY_NEWS
