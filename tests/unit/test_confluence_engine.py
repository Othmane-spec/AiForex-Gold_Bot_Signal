"""Unit tests for the Signal Confidence and Confluence Engine (0-100)."""

from decimal import Decimal
import pytest

from app.strategies.confluence_engine import ConfluenceEngine
from tests.unit.test_three_strategies import create_mock_market_analysis


def test_confluence_engine_high_quality():
    engine = ConfluenceEngine()
    analysis = create_mock_market_analysis(trend="BULLISH", regime="BULLISH_TREND")

    score = engine.evaluate(
        direction="BUY",
        strategy_name="EMA_PULLBACK",
        market_analysis=analysis,
        risk_reward=Decimal("2.6"),
        strategy_specific_aligned=True,
    )

    assert score.total_score >= 80
    assert score.quality_grade == "HIGH_QUALITY"
    assert score.h1_trend_score == 20
    assert score.m15_confirmation_score >= 12
    assert score.strategy_conditions_score == 20
    assert len(score.details) >= 5


def test_confluence_engine_reject_poor_alignment():
    engine = ConfluenceEngine()
    # Counter-trend setup: BUY into BEARISH_TREND
    analysis = create_mock_market_analysis(trend="BEARISH", regime="BEARISH_TREND")

    score = engine.evaluate(
        direction="BUY",
        strategy_name="EMA_PULLBACK",
        market_analysis=analysis,
        risk_reward=Decimal("1.5"),
        strategy_specific_aligned=False,
    )

    assert score.total_score < 70
    assert score.quality_grade == "REJECT"
    assert score.h1_trend_score == 0
