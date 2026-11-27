"""Unit tests for Loss Learning Engine, Pattern Detection, Shadow Mode, and Backtest."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pandas as pd

from app.learning.loss_analyzer import ForensicLossAnalyzer
from app.learning.parameter_advisor import ParameterAdvisor
from app.learning.pattern_detector import PatternDetector
from app.learning.shadow_mode import ShadowModeEngine
from app.learning.tp_sl_backtester import TpSlBacktestEngine
from app.learning.types import ForensicLossReport


def _create_sample_candles(
    start_time: datetime, count: int = 20, base_price: float = 3870.0
) -> pd.DataFrame:
    rows = []
    for i in range(count):
        t = start_time + timedelta(minutes=15 * i)
        rows.append(
            {
                "open_time": t,
                "open": base_price + i * 0.5,
                "high": base_price + i * 0.5 + 2.0,
                "low": base_price + i * 0.5 - 2.0,
                "close": base_price + i * 0.5 + 0.2,
            }
        )
    df = pd.DataFrame(rows)
    df.set_index("open_time", inplace=True)
    return df


def test_forensic_loss_analyzer_classifies_illiquid_hours() -> None:
    analyzer = ForensicLossAnalyzer()
    # Trade opened at 22:00 UTC (rollover window)
    opened = datetime(2026, 11, 12, 22, 0, tzinfo=UTC)
    closed = datetime(2026, 11, 12, 23, 0, tzinfo=UTC)
    candles = _create_sample_candles(
        opened - timedelta(hours=4), count=30, base_price=3874.70
    )

    report = analyzer.analyze_trade(
        trade_id="trade-1",
        signal_id="sig-1",
        symbol="XAUUSD",
        direction="SELL",
        strategy_name="EMA_PULLBACK",
        session_name="ASIAN_SESSION",
        opened_at=opened,
        closed_at=closed,
        entry_price=Decimal("3874.70"),
        stop_loss=Decimal("3889.00"),
        realized_r=Decimal("-1.00"),
        m15_candles=candles,
    )

    assert report.trade_id == "trade-1"
    assert "SESSION_ILLIQUID_HOURS" in report.contributing_factors
    assert report.sl_distance_points == Decimal("14.30")
    assert report.realized_r == Decimal("-1.00")


def test_forensic_loss_analyzer_classifies_weekend_hold() -> None:
    analyzer = ForensicLossAnalyzer()
    # Friday 20:00 UTC to Sunday 23:00 UTC (> 48 hours hold)
    opened = datetime(2026, 11, 13, 20, 0, tzinfo=UTC)  # Friday
    closed = datetime(2026, 11, 15, 23, 0, tzinfo=UTC)  # Sunday night
    candles = _create_sample_candles(
        opened - timedelta(hours=2), count=15, base_price=3875.0
    )

    report = analyzer.analyze_trade(
        trade_id="trade-2",
        signal_id="sig-2",
        symbol="XAUUSD",
        direction="SELL",
        strategy_name="MULTI_STRATEGY",
        session_name="NEW_YORK_SESSION",
        opened_at=opened,
        closed_at=closed,
        entry_price=Decimal("3875.00"),
        stop_loss=Decimal("3892.00"),
        realized_r=Decimal("-1.00"),
        m15_candles=candles,
    )

    assert "WEEKEND_HOLD" in report.contributing_factors


def test_pattern_detector_strictly_enforces_sample_support() -> None:
    detector = PatternDetector()
    base_time = datetime(2026, 11, 12, 10, 0, tzinfo=UTC)

    # Generate 5 reports with SESSION_ILLIQUID_HOURS (< 15 threshold)
    reports_small = [
        ForensicLossReport(
            trade_id=f"t-{i}",
            signal_id=f"s-{i}",
            symbol="XAUUSD",
            direction="SELL",
            strategy_name="MULTI_STRATEGY",
            session_name="ASIAN_SESSION",
            opened_at=base_time + timedelta(hours=i),
            closed_at=base_time + timedelta(hours=i + 1),
            entry_price=Decimal("3870.00"),
            stop_loss=Decimal("3885.00"),
            mfe=Decimal("2.0"),
            mae=Decimal("15.0"),
            realized_r=Decimal("-1.0"),
            sl_distance_points=Decimal("15.0"),
            atr_at_entry=Decimal("10.0"),
            sl_to_atr_ratio=Decimal("1.5"),
            primary_failure_factor="SESSION_ILLIQUID_HOURS",
            contributing_factors=("SESSION_ILLIQUID_HOURS",),
            evidence={},
        )
        for i in range(5)
    ]

    patterns_small = detector.detect_patterns(reports_small)
    assert len(patterns_small) == 1
    p_small = patterns_small[0]
    assert p_small.sample_support == 5
    assert not p_small.is_statistically_significant
    assert "MONITORING" in p_small.recommendation_summary

    # Generate 16 reports (>= 15 threshold)
    reports_large = [
        ForensicLossReport(
            trade_id=f"t-large-{i}",
            signal_id=f"s-large-{i}",
            symbol="XAUUSD",
            direction="SELL",
            strategy_name="MULTI_STRATEGY",
            session_name="ASIAN_SESSION",
            opened_at=base_time + timedelta(hours=i),
            closed_at=base_time + timedelta(hours=i + 1),
            entry_price=Decimal("3870.00"),
            stop_loss=Decimal("3885.00"),
            mfe=Decimal("2.0"),
            mae=Decimal("15.0"),
            realized_r=Decimal("-1.0"),
            sl_distance_points=Decimal("15.0"),
            atr_at_entry=Decimal("10.0"),
            sl_to_atr_ratio=Decimal("1.5"),
            primary_failure_factor="SESSION_ILLIQUID_HOURS",
            contributing_factors=("SESSION_ILLIQUID_HOURS",),
            evidence={},
        )
        for i in range(16)
    ]
    patterns_large = detector.detect_patterns(reports_large)
    assert patterns_large[0].is_statistically_significant
    assert patterns_large[0].sample_support == 16


def test_parameter_advisor_governance_and_shadow_isolation() -> None:
    detector = PatternDetector()
    base_time = datetime(2026, 11, 12, 10, 0, tzinfo=UTC)
    reports = [
        ForensicLossReport(
            trade_id=f"t-{i}",
            signal_id=f"s-{i}",
            symbol="XAUUSD",
            direction="SELL",
            strategy_name="MULTI_STRATEGY",
            session_name="ASIAN_SESSION",
            opened_at=base_time,
            closed_at=base_time + timedelta(hours=1),
            entry_price=Decimal("3870.00"),
            stop_loss=Decimal("3885.00"),
            mfe=Decimal("2.0"),
            mae=Decimal("15.0"),
            realized_r=Decimal("-1.0"),
            sl_distance_points=Decimal("15.0"),
            atr_at_entry=Decimal("10.0"),
            sl_to_atr_ratio=Decimal("1.5"),
            primary_failure_factor="SESSION_ILLIQUID_HOURS",
            contributing_factors=("SESSION_ILLIQUID_HOURS",),
            evidence={},
        )
        for i in range(10)
    ]
    patterns = detector.detect_patterns(reports)
    advisor = ParameterAdvisor()
    recs = advisor.generate_recommendations(
        patterns,
        in_sample_baseline_wr=Decimal("36.8"),
        in_sample_baseline_pf=Decimal("0.23"),
        out_of_sample_baseline_wr=Decimal("35.0"),
        out_of_sample_baseline_pf=Decimal("0.20"),
    )

    assert len(recs) >= 1
    for r in recs:
        assert r.requires_human_approval is True
        assert r.approved is False
        assert r.strategy_name == "MULTI_STRATEGY"


def test_shadow_mode_evaluation_and_rollback() -> None:
    engine = ShadowModeEngine()
    engine.deploy_shadow_candidate("candidate-v2")

    # Production vs shadow trade returns
    prod_r = [
        Decimal("0.40"),
        Decimal("-1.00"),
        Decimal("-1.00"),
        Decimal("0.40"),
        Decimal("-1.00"),
    ]
    shadow_r = [
        Decimal("0.40"),
        Decimal("0.00"),
        Decimal("-1.00"),
        Decimal("0.80"),
        Decimal("-1.00"),
    ]

    result = engine.evaluate_shadow_performance(
        candidate_id="candidate-v2",
        strategy_name="MULTI_STRATEGY",
        production_trades_r=prod_r,
        shadow_trades_r=shadow_r,
    )

    assert result.candidate_id == "candidate-v2"
    assert result.net_improvement_r > Decimal("0")
    assert result.recommended_for_promotion is True

    # Test immediate rollback
    engine.rollback_shadow("candidate-v2")
    assert engine._active_shadow_candidate is None


def test_tp_sl_backtester_scenarios_grid() -> None:
    engine = TpSlBacktestEngine()

    trades_data = [
        {
            "direction": "SELL",
            "entry": 3876.0,
            "stop_loss": 3902.0,
            "outcome": "PARTIAL_WIN",
            "atr": 10.0,
            "candles": None,  # Will fallback to reported outcome
        },
        {
            "direction": "BUY",
            "entry": 3880.0,
            "stop_loss": 3865.0,
            "outcome": "LOSS",
            "atr": 10.0,
            "candles": None,
        },
    ]

    results = engine.run_scenarios(trades_data, {})
    assert len(results) == 6
    scenario_names = [r.scenario_name for r in results]
    assert "BASE_40_35_25_IMMEDIATE_BE" in scenario_names
    assert "BASE_40_35_25_ATR_TRAILING" in scenario_names
    assert "BASE_40_35_25_M15_STRUCTURE_TRAILING" in scenario_names
    assert "PROP_50_30_20_IMMEDIATE_BE" in scenario_names
    assert "PROP_50_30_20_ATR_TRAILING" in scenario_names
    assert "PROP_50_30_20_M15_STRUCTURE_TRAILING" in scenario_names
