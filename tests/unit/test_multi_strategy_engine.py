"""Unit tests for MultiStrategyEngine arbitration and regime routing."""

from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.strategies.base_strategy import StrategyContext, StrategyDecision
from app.strategies.multi_strategy_engine import MultiStrategyEngine
from tests.unit.test_three_strategies import create_mock_market_analysis


class DummyBuyStrategy:
    name = "DUMMY_BUY"
    version = "1.0.0"

    def evaluate(self, context: StrategyContext) -> StrategyDecision:
        return StrategyDecision(
            decision="BUY",
            symbol=context.symbol,
            direction="BUY",
            reason="dummy buy",
            entry_min=Decimal("2024.80"),
            entry_max=Decimal("2025.00"),
            stop_loss=Decimal("2020.00"),
            take_profit=Decimal("2035.00"),
            risk_reward=Decimal("2.0"),
            strategy_name=self.name,
        )


class DummySellStrategy:
    name = "DUMMY_SELL"
    version = "1.0.0"

    def evaluate(self, context: StrategyContext) -> StrategyDecision:
        return StrategyDecision(
            decision="SELL",
            symbol=context.symbol,
            direction="SELL",
            reason="dummy sell",
            entry_min=Decimal("2024.80"),
            entry_max=Decimal("2025.00"),
            stop_loss=Decimal("2030.00"),
            take_profit=Decimal("2015.00"),
            risk_reward=Decimal("2.0"),
            strategy_name=self.name,
        )


@pytest.mark.parametrize(
    ("buy_score", "sell_score", "expected"),
    [(65, 83, "NO_TRADE"), (54, 83, "SELL")],
)
def test_multi_strategy_arbitrates_conflict(
    monkeypatch, buy_score, sell_score, expected
):
    engine = MultiStrategyEngine(strategies=(DummyBuyStrategy(), DummySellStrategy()))
    scores = {"BUY": buy_score, "SELL": sell_score}
    monkeypatch.setattr(
        engine._confluence,
        "evaluate",
        lambda *, direction, **kwargs: SimpleNamespace(
            total_score=scores[direction], quality_grade="TEST"
        ),
    )
    analysis = create_mock_market_analysis(trend="BULLISH", regime="BULLISH_TREND")
    context = StrategyContext(
        symbol="XAUUSD",
        timeframe="M15",
        bid=Decimal("2024.80"),
        ask=Decimal("2025.00"),
        spread=Decimal("0.20"),
        max_spread=Decimal("0.50"),
        atr=Decimal("5.0"),
        min_risk_reward=Decimal("2.0"),
        h1_structure=analysis.h1_structure,
        m15_structure=analysis.m15_structure,
        m15_close=Decimal("2025.0"),
        m15_pullback=True,
        bullish_confirmation=True,
        bearish_confirmation=False,
        news_status="CLEAR",
        market_analysis=analysis,
    )

    decision = engine.evaluate_all(context, analysis)
    assert decision.decision == expected
    if expected == "NO_TRADE":
        assert "conflicting directional signals" in decision.reason
    else:
        assert decision.strategy_name == DummySellStrategy.name
        assert decision.confidence_score == sell_score


def test_multi_strategy_selects_high_confluence():
    engine = MultiStrategyEngine(strategies=(DummyBuyStrategy(),))
    analysis = create_mock_market_analysis(trend="BULLISH", regime="BULLISH_TREND")
    context = StrategyContext(
        symbol="XAUUSD",
        timeframe="M15",
        bid=Decimal("2024.80"),
        ask=Decimal("2025.00"),
        spread=Decimal("0.20"),
        max_spread=Decimal("0.50"),
        atr=Decimal("5.0"),
        min_risk_reward=Decimal("2.0"),
        h1_structure=analysis.h1_structure,
        m15_structure=analysis.m15_structure,
        m15_close=Decimal("2025.0"),
        m15_pullback=True,
        bullish_confirmation=True,
        bearish_confirmation=False,
        news_status="CLEAR",
        market_analysis=analysis,
    )

    decision = engine.evaluate_all(context, analysis)
    assert decision.decision == "BUY"
    assert decision.confidence_score >= 70
    assert decision.strategy_name == "DUMMY_BUY"
