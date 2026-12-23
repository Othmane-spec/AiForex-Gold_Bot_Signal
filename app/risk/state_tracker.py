"""Portfolio risk state: account-scoped evidence and signal reservations."""

import threading
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.database.models.entities import (
    PerformanceTrade,
    RiskAssessment,
    Signal,
    SystemEvent,
)
from app.performance.broker_history import VERSION as BROKER_RECONCILIATION_VERSION

ZERO = Decimal("0")


def utc(value: datetime) -> datetime:
    return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class PortfolioRiskSnapshot:
    simultaneous_trades: int
    daily_drawdown: Decimal
    daily_risk_allocated: Decimal
    consecutive_losses: int
    cooldown_active: bool
    reserved_signals: int = 0
    broker_positions: int | None = None
    reasons: tuple[str, ...] = ()
    basis: str = "OFFLINE_ESTIMATE"


@dataclass(frozen=True, slots=True)
class AccountDayReference:
    """Verified UTC opening equity and signed cumulative external cash flow."""

    account_key: str
    currency: str
    day_start: datetime
    equity_at_start: Decimal
    net_cashflow: Decimal
    observed_at: datetime
    proof: str
    losses: int
    cooldown_until: datetime | None = None


def account_drawdown(equity: Decimal, reference: AccountDayReference) -> Decimal:
    """Equity change net of deposits/withdrawals, including floating PnL."""
    if any(
        not x.is_finite()
        for x in (equity, reference.equity_at_start, reference.net_cashflow)
    ):
        raise ValueError("invalid account drawdown inputs")
    if equity <= 0 or reference.equity_at_start <= 0:
        raise ValueError("non-positive equity")
    return max(
        ZERO,
        (reference.equity_at_start + reference.net_cashflow - equity)
        / reference.equity_at_start,
    )


def load_account_reference(
    session: Session, account: str, currency: str, now: datetime
) -> AccountDayReference | None:
    """No automatic baseline reconstruction or use of SIMULATED results."""
    day = utc(now).replace(hour=0, minute=0, second=0, microsecond=0)
    rows = session.scalars(
        select(SystemEvent)
        .where(
            SystemEvent.event_type == "RISK_ACCOUNT_DAY_REFERENCE_V4",
            SystemEvent.occurred_at >= day,
            SystemEvent.occurred_at <= utc(now),
        )
        .order_by(SystemEvent.occurred_at.desc())
    ).all()
    for row in rows:
        meta = row.event_metadata or {}
        if meta.get("account_key") != account or meta.get("currency") != currency:
            continue
        try:
            if meta.get("source") != "BROKER_ACCOUNT_HISTORY_VERIFIED":
                return None
            if not isinstance(meta.get("proof"), str) or not meta["proof"].strip():
                return None
            if any(
                datetime.fromisoformat(meta[name]).tzinfo is None
                for name in ("day_start", "observed_at")
            ):
                return None
            if (
                meta.get("cooldown_until")
                and datetime.fromisoformat(meta["cooldown_until"]).tzinfo is None
            ):
                return None
            ref = AccountDayReference(
                account,
                currency,
                utc(datetime.fromisoformat(meta["day_start"])),
                Decimal(meta["equity_at_start"]),
                Decimal(meta["net_cashflow"]),
                utc(datetime.fromisoformat(meta["observed_at"])),
                str(meta["proof"]),
                int(meta["losses"]),
                utc(datetime.fromisoformat(meta["cooldown_until"]))
                if meta.get("cooldown_until")
                else None,
            )
            if ref.day_start != day or not ref.proof.strip() or ref.losses < 0:
                return None
            if (
                not ZERO
                <= Decimal(str((utc(now) - ref.observed_at).total_seconds()))
                <= 120
            ):
                return None
            return ref
        except (KeyError, TypeError, ValueError, InvalidOperation):
            return None
    return None


def lock_risk_reservations(session: Session) -> bool:
    """Serialize the global signal budget in the caller's PostgreSQL transaction."""
    if session.get_bind().dialect.name == "postgresql":
        return bool(session.scalar(text("select pg_try_advisory_xact_lock(76244104)")))
    return True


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
    account_key: str | None = None,
    currency: str = "USD",
    pending_orders: int | None = None,
    require_qualified_account: bool = False,
    broker_reference: AccountDayReference | None = None,
) -> PortfolioRiskSnapshot:
    current = utc(now or datetime.now(UTC))
    day = current.replace(hour=0, minute=0, second=0, microsecond=0)
    reasons: list[str] = []
    # Historical risk assessments, not the current percentage times arbitrary signals.
    rows = session.execute(
        select(Signal, RiskAssessment)
        .outerjoin(RiskAssessment, RiskAssessment.signal_id == Signal.id)
        .where(Signal.generated_at >= day, Signal.generated_at <= current)
    ).all()
    budget = ZERO
    reserved = 0
    for sig, assessment in rows:
        if sig.status in {"REJECTED", "CANDIDATE", "EXPIRED", "CANCELLED"}:
            continue
        pending = sig.status in {
            "VALIDATED",
            "SENT",
            "ACCEPTED",
            "AI_PENDING",
            "EXECUTION_CONFIRMED",
            "CLOSE_REPORTED",
        }
        if pending and utc(sig.expires_at) <= current:
            continue
        if pending:
            reserved += 1
        if assessment is not None and assessment.decision != "APPROVED":
            if require_qualified_account:
                reasons.append("active signal without approved risk assessment")
            continue
        if assessment is None and require_qualified_account:
            reasons.append("signal reservation lacks persisted risk assessment")
        fraction = (
            assessment.risk_per_trade if assessment is not None else risk_per_trade
        )
        if not fraction.is_finite() or fraction <= 0:
            reasons.append("invalid reservation amount")
            continue
        budget += fraction

    # Cross-midnight active signal reservations count toward concurrent slots.
    overnight = session.scalars(
        select(Signal).where(
            Signal.generated_at < day,
            Signal.expires_at > current,
            Signal.status.in_(
                (
                    "VALIDATED",
                    "SENT",
                    "ACCEPTED",
                    "AI_PENDING",
                    "EXECUTION_CONFIRMED",
                    "CLOSE_REPORTED",
                )
            ),
        )
    ).all()
    reserved += len(overnight)
    for sig in overnight:
        overnight_assessment = session.scalar(
            select(RiskAssessment).where(RiskAssessment.signal_id == sig.id)
        )
        if (
            overnight_assessment is None
            or overnight_assessment.decision != "APPROVED"
            or not overnight_assessment.risk_per_trade.is_finite()
            or overnight_assessment.risk_per_trade <= 0
        ):
            reasons.append("unqualified overnight reservation")
        else:
            budget += overnight_assessment.risk_per_trade

    trades = session.scalars(
        select(PerformanceTrade)
        .where(
            PerformanceTrade.source == "ACTUAL",
            PerformanceTrade.status == "CLOSED",
            PerformanceTrade.closed_at.is_not(None),
            PerformanceTrade.closed_at <= current,
        )
        .order_by(PerformanceTrade.closed_at)
    ).all()
    verified = []
    for trade in trades:
        meta = trade.performance_metadata or {}
        if (
            meta.get("reconciliation_version") == BROKER_RECONCILIATION_VERSION
            and meta.get("match_status") == "MATCHED"
            and meta.get("currency") == currency
            and (not account_key or meta.get("account_key") == account_key)
            and trade.realized_pnl is not None
            and trade.realized_pnl.is_finite()
        ):
            verified.append(trade)

    # Reset consumed streak at the end of a cooldown; UTC day rollover resets
    # the streak but a cooldown triggered before midnight may carry over.
    losses = 0
    cooldown_until = None
    last_day = None
    for trade in verified:
        assert trade.closed_at is not None and trade.realized_pnl is not None
        at = utc(trade.closed_at)
        if last_day != at.date() or (
            cooldown_until is not None and at >= cooldown_until
        ):
            losses = 0
        last_day = at.date()
        if trade.realized_pnl < ZERO:
            losses += 1
            if losses >= max_consecutive_losses:
                cooldown_until = at + timedelta(minutes=cooldown_duration_minutes)
        else:
            losses = 0
    cooling = cooldown_until is not None and current < cooldown_until
    if not cooling and (cooldown_until is not None or last_day != current.date()):
        losses = 0

    ref = (
        load_account_reference(session, account_key, currency, current)
        if account_key
        else None
    )
    if broker_reference is not None:
        candidate = broker_reference
        if (
            candidate.account_key == account_key
            and candidate.currency == currency
            and candidate.day_start == day
            and candidate.observed_at.tzinfo is not None
            and -2 <= (current - utc(candidate.observed_at)).total_seconds() <= 120
            and candidate.proof.strip()
            and candidate.losses >= 0
        ):
            ref = candidate
    if require_qualified_account:
        if not account_key or ref is None:
            reasons.append("qualified account day reference/cash flow unavailable")
            drawdown = max_daily_drawdown
        else:
            try:
                drawdown = account_drawdown(account_equity, ref)
                # Broker account-level streak includes external closes.
                cooling = bool(ref.cooldown_until and current < ref.cooldown_until)
                losses = (
                    ref.losses if cooling or ref.losses < max_consecutive_losses else 0
                )
                if ref.losses >= max_consecutive_losses and ref.cooldown_until is None:
                    reasons.append("broker loss streak cooldown evidence unavailable")
            except ValueError as exc:
                drawdown = max_daily_drawdown
                reasons.append(str(exc))
        if broker_open_positions is None or pending_orders is None:
            reasons.append("complete account open/pending exposure unavailable")
        elif broker_open_positions > 0 or pending_orders > 0:
            reasons.append("existing broker exposure not fully risk-qualified")
        simultaneous = (broker_open_positions or 0) + (pending_orders or 0) + reserved
    else:
        # This compatibility calculation is offline diagnostic only. Do not
        # use it to qualify actual account drawdown without a reference.
        today_pnl = sum(
            (
                t.realized_pnl
                for t in verified
                if t.closed_at is not None
                and utc(t.closed_at) >= day
                and t.realized_pnl is not None
            ),
            ZERO,
        )
        if not account_equity.is_finite() or account_equity <= ZERO:
            drawdown = max_daily_drawdown
        else:
            floating = (
                min(ZERO, account_equity - account_balance)
                if account_balance is not None and account_balance.is_finite()
                else ZERO
            )
            drawdown = max(ZERO, -(today_pnl + floating) / account_equity)
        if broker_open_positions is None:
            broker_open_positions = len(
                session.scalars(
                    select(PerformanceTrade).where(
                        PerformanceTrade.source == "ACTUAL",
                        PerformanceTrade.status.in_(("OPEN", "UNMATCHED")),
                    )
                ).all()
            )
        simultaneous = broker_open_positions
    return PortfolioRiskSnapshot(
        simultaneous,
        drawdown,
        budget,
        losses,
        cooling,
        reserved,
        broker_open_positions,
        tuple(dict.fromkeys(reasons)),
        "BROKER_QUALIFIED" if require_qualified_account and ref else "OFFLINE_ESTIMATE",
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
