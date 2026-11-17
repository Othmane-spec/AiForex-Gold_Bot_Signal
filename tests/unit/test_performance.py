from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.performance.metrics import MetricTrade, calculate_metrics
from app.performance.outcome_engine import (
    OutcomeCandle,
    OutcomeSignal,
    evaluate_simulated_signal,
)


def _signal() -> OutcomeSignal:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return OutcomeSignal(
        direction="BUY",
        entry=Decimal("100"),
        stop_loss=Decimal("90"),
        take_profit_1=Decimal("105"),
        take_profit_2=Decimal("110"),
        take_profit_3=Decimal("120"),
        generated_at=start,
        expires_at=start + timedelta(hours=4),
    )


def test_simulated_partial_targets_use_configured_allocations() -> None:
    signal = _signal()
    candles = [
        OutcomeCandle(signal.generated_at, Decimal("101"), Decimal("99")),
        OutcomeCandle(signal.generated_at + timedelta(hours=1), Decimal("106"), Decimal("100")),
        OutcomeCandle(signal.generated_at + timedelta(hours=2), Decimal("111"), Decimal("105")),
        OutcomeCandle(signal.generated_at + timedelta(hours=3), Decimal("121"), Decimal("109")),
    ]

    result = evaluate_simulated_signal(signal, candles)

    assert result.outcome == "WIN"
    assert [exit.target for exit in result.exits] == ["TP1", "TP2", "TP3"]
    assert result.realized_r == Decimal("1.05")


def test_simulation_marks_same_candle_stop_and_target_ambiguous() -> None:
    signal = _signal()
    candles = [
        OutcomeCandle(signal.generated_at, Decimal("106"), Decimal("89")),
    ]

    result = evaluate_simulated_signal(signal, candles)

    assert result.outcome == "AMBIGUOUS"


def test_metrics_use_positive_realized_partial_wins_in_win_rate() -> None:
    metrics = calculate_metrics(
        [
            MetricTrade("WIN", Decimal("2"), Decimal("200")),
            MetricTrade("PARTIAL_WIN", Decimal("0.3"), Decimal("30")),
            MetricTrade("LOSS", Decimal("-1"), Decimal("-100")),
            MetricTrade("OPEN", Decimal("0")),
        ]
    )

    assert metrics["total_trades"] == 3
    assert metrics["wins"] == 1
    assert metrics["partial_wins"] == 1
    assert round(float(metrics["win_rate"]), 6) == round(200 / 3, 6)
    assert metrics["profit_factor"] == Decimal("2.3")
