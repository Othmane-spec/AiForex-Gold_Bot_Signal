"""Tracker for daily risk budget, consecutive losses, and cooldowns."""

import threading
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models.entities import PerformanceTrade, Signal


@dataclass(frozen=True, slots=True)
class PortfolioRiskSnapshot:
    """Real-time portfolio risk state hydrated from persisted trades and signals."""

    simultaneous_trades: int
    daily_drawdown: Decimal
    daily_risk_allocated: Decimal
    consecutive_losses: int
    cooldown_active: bool


def compute_portfolio_risk_snapshot(
    session: Session,
    *,
    account_equity: Decimal,
    account_balance: Decimal | None = None,
    broker_open_positions: int | None = None,
    risk_per_trade: Decimal = Decimal("0.005"),
    max_daily_drawdown: Decimal = Decimal("0.02"),
    max_consecutive_losses: int = 3,
    cooldown_duration_minutes: int = 30,
    now: datetime | None = None,
) -> PortfolioRiskSnapshot:
    """Compute actual open exposure, daily drawdown, loss streak, and cooldown."""
    current = now or datetime.now(UTC)
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    day_start = current.replace(hour=0, minute=0, second=0, microsecond=0)

    open_trades_count = broker_open_positions
    if open_trades_count is None:
        open_trades_count = int(
            session.scalar(
                select(func.count(PerformanceTrade.id)).where(
                    PerformanceTrade.source == "ACTUAL",
                    PerformanceTrade.status == "OPEN",
                )
            )
            or 0
        )

    # Today's realized PnL across closed trades
    today_closed_pnls = session.scalars(
        select(PerformanceTrade.realized_pnl).where(
            PerformanceTrade.source == "ACTUAL",
            PerformanceTrade.status == "CLOSED",
            PerformanceTrade.closed_at >= day_start,
            PerformanceTrade.realized_pnl.is_not(None),
        )
    ).all()
    today_net_pnl = sum((Decimal(str(p)) for p in today_closed_pnls), Decimal("0"))

    if account_equity <= Decimal("0"):
        # Fail closed when equity is invalid/non-positive
        daily_dd = max_daily_drawdown
    else:
        realized_dd = (
            abs(today_net_pnl) / account_equity
            if today_net_pnl < Decimal("0")
            else Decimal("0")
        )
        floating_dd = Decimal("0")
        if account_balance is not None and account_balance > Decimal("0"):
            if account_equity < account_balance:
                floating_dd = (account_balance - account_equity) / account_balance
        daily_dd = max(realized_dd, floating_dd)

    # Today's allocated risk across non-rejected signals
    today_approved_signals = int(
        session.scalar(
            select(func.count(Signal.id)).where(
                Signal.generated_at >= day_start,
                Signal.status != "REJECTED",
            )
        )
        or 0
    )
    daily_risk_allocated = risk_per_trade * Decimal(today_approved_signals)

    # Consecutive losses & cooldown from latest closed trades
    recent_closed = session.execute(
        select(PerformanceTrade.realized_pnl, PerformanceTrade.closed_at)
        .where(
            PerformanceTrade.source == "ACTUAL",
            PerformanceTrade.status == "CLOSED",
            PerformanceTrade.closed_at.is_not(None),
        )
        .order_by(PerformanceTrade.closed_at.desc())
        .limit(20)
    ).all()

    consecutive_losses = 0
    last_loss_at: datetime | None = None
    for pnl_val, closed_at in recent_closed:
        pnl_dec = Decimal(str(pnl_val)) if pnl_val is not None else Decimal("0")
        if pnl_dec < Decimal("0"):
            consecutive_losses += 1
            if last_loss_at is None and closed_at is not None:
                last_loss_at = (
                    closed_at.astimezone(UTC)
                    if closed_at.tzinfo
                    else closed_at.replace(tzinfo=UTC)
                )
        else:
            break

    cooldown_active = False
    if consecutive_losses >= max_consecutive_losses and last_loss_at is not None:
        if current - last_loss_at < timedelta(minutes=cooldown_duration_minutes):
            cooldown_active = True

    return PortfolioRiskSnapshot(
        simultaneous_trades=open_trades_count,
        daily_drawdown=daily_dd,
        daily_risk_allocated=daily_risk_allocated,
        consecutive_losses=consecutive_losses,
        cooldown_active=cooldown_active,
    )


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
        """Register trade close outcome; update streak and trigger cooldown."""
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
            dur = (
                timedelta(minutes=duration_minutes)
                if duration_minutes
                else self._cooldown_duration
            )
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
            # Consecutive loss streak persists across midnight; daily budget resets.
