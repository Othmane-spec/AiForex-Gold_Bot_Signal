import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database.models.base import Base
from app.database.models.entities import (
    MarketCandle,
    PerformanceTrade,
    Signal,
    Strategy,
    Symbol,
)
from app.performance.metrics import MetricTrade, calculate_metrics
from app.performance.outcome_engine import (
    OutcomeCandle,
    OutcomeSignal,
    evaluate_simulated_signal,
)
from app.performance.simulation import evaluate_expired_signals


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
        OutcomeCandle(
            signal.generated_at + timedelta(hours=1), Decimal("106"), Decimal("101")
        ),
        OutcomeCandle(
            signal.generated_at + timedelta(hours=2), Decimal("111"), Decimal("105")
        ),
        OutcomeCandle(
            signal.generated_at + timedelta(hours=3), Decimal("121"), Decimal("109")
        ),
    ]

    result = evaluate_simulated_signal(
        signal,
        candles,
        interval=timedelta(hours=1),
        as_of=signal.generated_at + timedelta(hours=4),
    )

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


def test_evaluate_expired_signals_preserves_legacy_rejected_results() -> None:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    now = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

    with Session(engine) as session:
        symbol = Symbol(
            id=uuid.uuid4(),
            canonical_name="XAUUSD",
            broker_symbol="XAUUSDm",
            instrument_type="metals",
            active=True,
        )
        strategy = Strategy(
            id=uuid.uuid4(),
            name="trend_pullback",
            version="1.0.0",
            configuration={},
            active=True,
        )
        session.add_all([symbol, strategy])
        session.flush()

        # 1. Approved signal
        approved_signal = Signal(
            id=uuid.uuid4(),
            symbol_id=symbol.id,
            strategy_id=strategy.id,
            idempotency_key=str(uuid.uuid4()),
            timeframe="M15",
            direction="BUY",
            status="VALIDATED",
            entry_min=Decimal("2600.00"),
            entry_max=Decimal("2600.00"),
            stop_loss=Decimal("2590.00"),
            take_profit=Decimal("2620.00"),
            take_profit_1=Decimal("2610.00"),
            take_profit_2=Decimal("2620.00"),
            take_profit_3=Decimal("2630.00"),
            risk_reward=Decimal("2.0"),
            confidence=Decimal("0.85"),
            generated_at=now,
            expires_at=now + timedelta(hours=4),
        )
        # 2. Rejected signal
        rejected_signal = Signal(
            id=uuid.uuid4(),
            symbol_id=symbol.id,
            strategy_id=strategy.id,
            idempotency_key=str(uuid.uuid4()),
            timeframe="M15",
            direction="BUY",
            status="REJECTED",
            entry_min=Decimal("2600.00"),
            entry_max=Decimal("2600.00"),
            stop_loss=Decimal("2590.00"),
            take_profit=Decimal("2620.00"),
            take_profit_1=Decimal("2610.00"),
            take_profit_2=Decimal("2620.00"),
            take_profit_3=Decimal("2630.00"),
            risk_reward=Decimal("2.0"),
            confidence=Decimal("0.85"),
            generated_at=now,
            expires_at=now + timedelta(hours=4),
        )
        # Pre-existing simulated trade remains immutable, even if rejected.
        bad_trade = PerformanceTrade(
            id=uuid.uuid4(),
            signal_id=rejected_signal.id,
            source="SIMULATED",
            status="CLOSED",
            outcome="LOSS",
            entry_price=Decimal("2600.00"),
        )
        session.add_all([approved_signal, rejected_signal, bad_trade])

        # Candles that trigger entry and outcome
        candles = [
            MarketCandle(
                id=uuid.uuid4(),
                symbol_id=symbol.id,
                timeframe="M15",
                open_time=now + timedelta(minutes=15),
                open=Decimal("2600.00"),
                high=Decimal("2615.00"),
                low=Decimal("2599.00"),
                close=Decimal("2612.00"),
                tick_volume=100,
                spread=10,
                is_complete=True,
            ),
        ]
        session.add_all(candles)
        session.commit()

        # Run evaluation
        evaluate_expired_signals(session, now=now + timedelta(hours=1))

        # Check outcomes
        trades = session.scalars(select(PerformanceTrade)).all()
        # No legacy signal is re-evaluated or purged.
        assert len(trades) == 1
        assert trades[0].signal_id == rejected_signal.id
        assert trades[0].source == "SIMULATED"
