"""Persistent thread-safe tracker for daily risk budget, consecutive losses, and cooldowns."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
import threading


@dataclass(frozen=True, slots=True)
class RiskTrackerState:
    """Current cumulative risk metrics for the trading day."""

    date: date
    daily_risk_allocated: Decimal
    consecutive_losses: int
    cooldown_until: datetime | None
    active_symbols: tuple[str, ...]


class RiskStateTracker:
    """Track daily risk expenditure, loss streaks, and cooldown windows."""

    def __init__(
        self,
        max_daily_risk_budget: Decimal = Decimal("0.02"),
        max_consecutive_losses: int = 3,
        cooldown_duration_minutes: int = 30,
    ) -> None:
        self._max_daily_budget = max_daily_risk_budget
        self._max_consecutive_losses = max_consecutive_losses
        self._cooldown_duration = timedelta(minutes=cooldown_duration_minutes)
        self._lock = threading.Lock()

        self._current_date: date = datetime.now(UTC).date()
        self._daily_risk_allocated: Decimal = Decimal("0")
        self._consecutive_losses: int = 0
        self._cooldown_until: datetime | None = None
        self._active_symbols: set[str] = set()

    def record_signal_approval(self, symbol: str, risk_per_trade: Decimal) -> None:
        """Register an approved signal and increment daily risk allocation."""
        with self._lock:
            self._roll_date_if_needed()
            self._daily_risk_allocated += risk_per_trade
            self._active_symbols.add(symbol)

    def record_trade_outcome(self, symbol: str, pnl: Decimal) -> None:
        """Register trade close outcome; update streak and trigger cooldown if needed."""
        with self._lock:
            self._roll_date_if_needed()
            self._active_symbols.discard(symbol)
            if pnl < Decimal("0"):
                self._consecutive_losses += 1
                if self._consecutive_losses >= self._max_consecutive_losses:
                    self._cooldown_until = datetime.now(UTC) + self._cooldown_duration
            else:
                self._consecutive_losses = 0

    def trigger_rejection_cooldown(self, duration_minutes: int | None = None) -> None:
        """Enforce cooldown after a severe risk rejection or invalidation."""
        with self._lock:
            dur = timedelta(minutes=duration_minutes) if duration_minutes else self._cooldown_duration
            self._cooldown_until = datetime.now(UTC) + dur

    def is_cooldown_active(self, now: datetime | None = None) -> bool:
        """Check whether the cooldown window is currently active."""
        with self._lock:
            if self._cooldown_until is None:
                return False
            current = now or datetime.now(UTC)
            if current >= self._cooldown_until:
                self._cooldown_until = None
                return False
            return True

    def get_state(self) -> RiskTrackerState:
        """Snapshot current tracker state."""
        with self._lock:
            self._roll_date_if_needed()
            return RiskTrackerState(
                date=self._current_date,
                daily_risk_allocated=self._daily_risk_allocated,
                consecutive_losses=self._consecutive_losses,
                cooldown_until=self._cooldown_until,
                active_symbols=tuple(sorted(self._active_symbols)),
            )

    def _roll_date_if_needed(self) -> None:
        """Reset daily counters at 00:00 UTC."""
        today = datetime.now(UTC).date()
        if today > self._current_date:
            self._current_date = today
            self._daily_risk_allocated = Decimal("0")
            # Note: consecutive losses streak does not necessarily reset on midnight, but daily budget does
