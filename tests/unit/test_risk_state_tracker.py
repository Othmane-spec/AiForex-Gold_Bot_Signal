"""Unit tests for RiskStateTracker."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import pytest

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
