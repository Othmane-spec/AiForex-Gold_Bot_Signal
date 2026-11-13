"""Session performance evaluator tests."""

from decimal import Decimal

from app.learning.session_evaluator import (
    SessionPerformanceEvaluator,
    SessionTradeOutcome,
)


def test_session_evaluator_requires_governance_sample_before_recommendation() -> None:
    report = SessionPerformanceEvaluator().evaluate(
        [
            SessionTradeOutcome(
                session="LONDON",
                strategy="LIQUIDITY_SWEEP_MSS",
                pnl=Decimal("100"),
                r_multiple=Decimal("2"),
                tp1_hit=True,
                tp2_hit=True,
                tp3_hit=False,
                mfe=Decimal("3"),
                mae=Decimal("1"),
            )
        ]
    )[0]

    assert report.win_rate == Decimal("1")
    assert report.recommendation is not None
