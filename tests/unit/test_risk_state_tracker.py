"""Unit tests for RiskStateTracker."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.risk.state_tracker import RiskStateTracker


def test_daily_risk_budget_tracking():
    tracker = RiskStateTracker(max_daily_risk_budget=Decimal("0.02"))
    state = tracker.get_state()
    assert state.daily_risk_allocated == Decimal("0")

    tracker.record_signal_approval("XAUUSD", Decimal("0.005"))
    tracker.record_signal_approval("EURUSD", Decimal("0.005"))
    state = tracker.get_state()
    assert state.daily_risk_allocated == Decimal("0.010")


def test_consecutive_losses_triggers_cooldown():
    tracker = RiskStateTracker(max_consecutive_losses=3, cooldown_duration_minutes=30)
    assert not tracker.is_cooldown_active()

    tracker.record_trade_outcome("XAUUSD", Decimal("-50.00"))  # Loss 1
    assert not tracker.is_cooldown_active()
    assert tracker.get_state().consecutive_losses == 1

    tracker.record_trade_outcome("XAUUSD", Decimal("-50.00"))  # Loss 2
    assert not tracker.is_cooldown_active()

    tracker.record_trade_outcome("XAUUSD", Decimal("-50.00"))  # Loss 3
    assert tracker.is_cooldown_active()
    assert tracker.get_state().consecutive_losses == 3

    # Win resets streak
    tracker.record_trade_outcome("XAUUSD", Decimal("100.00"))
    assert tracker.get_state().consecutive_losses == 0


def test_compute_portfolio_risk_snapshot_from_db_trades() -> None:
    from decimal import Decimal

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.database.models.base import Base
    from app.database.models.entities import PerformanceTrade, Signal
    from app.database.repositories import StrategyRepository, SymbolRepository
    from app.risk.state_tracker import compute_portfolio_risk_snapshot

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    now = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)

    with Session(engine) as session:
        sym = SymbolRepository(session).upsert_mapping("XAUUSD", "XAUUSDm", "metal")
        strat = StrategyRepository(session).create("trend_pullback", "1.0.0", {})

        for i, (status, pnl, mins_ago) in enumerate(
            [
                ("OPEN", None, 10),
                ("CLOSED", Decimal("-120"), 20),
                ("CLOSED", Decimal("-80"), 40),
                ("CLOSED", Decimal("-50"), 60),
            ]
        ):
            sig = Signal(
                symbol_id=sym.id,
                strategy_id=strat.id,
                timeframe="M15",
                direction="BUY",
                status="SENT",
                idempotency_key=f"risk-snap-{i}",
                entry_min=Decimal("2650"),
                entry_max=Decimal("2651"),
                stop_loss=Decimal("2640"),
                take_profit=Decimal("2670"),
                risk_reward=Decimal("2"),
                generated_at=now - timedelta(minutes=mins_ago + 15),
                expires_at=now + timedelta(minutes=30),
            )
            session.add(sig)
            session.flush()
            trade = PerformanceTrade(
                signal_id=sig.id,
                source="ACTUAL",
                status=status,
                outcome="OPEN" if status == "OPEN" else "LOSS",
                entry_price=Decimal("2650"),
                realized_pnl=pnl,
                opened_at=now - timedelta(minutes=mins_ago + 10),
                closed_at=None
                if status == "OPEN"
                else now - timedelta(minutes=mins_ago),
                performance_metadata={
                    "reconciliation_version": "broker-v3",
                    "match_status": "MATCHED",
                    "currency": "USD",
                },
            )
            session.add(trade)
            session.add(
                PerformanceTrade(
                    signal_id=sig.id,
                    source="SIMULATED",
                    status=status,
                    outcome="OPEN" if status == "OPEN" else "WIN",
                    entry_price=trade.entry_price,
                    realized_pnl=None if status == "OPEN" else Decimal("5000"),
                    opened_at=trade.opened_at,
                    closed_at=trade.closed_at,
                    performance_metadata={},
                )
            )
        session.commit()

        snap = compute_portfolio_risk_snapshot(
            session,
            account_equity=Decimal("10000"),
            account_balance=Decimal("10000"),
            now=now,
        )
        assert snap.simultaneous_trades == 1
        # -250 / 10000 = 0.025 (2.5%)
        assert snap.daily_drawdown == Decimal("0.025")
        assert snap.consecutive_losses == 3
        assert snap.cooldown_active is True
        assert snap.daily_risk_allocated == Decimal("0.020")

        live_snapshot = compute_portfolio_risk_snapshot(
            session,
            account_equity=Decimal("10000"),
            broker_open_positions=0,
            now=now,
        )
        assert live_snapshot.simultaneous_trades == 0
        assert live_snapshot.daily_drawdown == snap.daily_drawdown
        assert live_snapshot.cooldown_active == snap.cooldown_active
