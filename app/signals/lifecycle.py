"""Idempotent signal lifecycle service."""

from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from app.signals.state import (
    ExecutionRecord,
    OutcomeRecord,
    SignalLifecycleError,
    SignalRecord,
    SignalStatus,
    SignalStore,
)


class SignalLifecycleService:
    """Apply explicit transitions and keep manual execution separate."""

    _allowed = {
        SignalStatus.CANDIDATE: {SignalStatus.VALIDATED},
        SignalStatus.VALIDATED: {SignalStatus.SENT, SignalStatus.EXPIRED},
        SignalStatus.SENT: {
            SignalStatus.ACCEPTED,
            SignalStatus.REJECTED,
            SignalStatus.EXPIRED,
        },
        SignalStatus.ACCEPTED: {SignalStatus.EXECUTION_CONFIRMED},
        SignalStatus.EXECUTION_CONFIRMED: {SignalStatus.CLOSED},
        SignalStatus.REJECTED: set(),
        SignalStatus.CLOSED: set(),
        SignalStatus.EXPIRED: set(),
    }

    def __init__(
        self,
        store: SignalStore,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        allowed_actor_ids: frozenset[str] | None = None,
    ) -> None:
        self._store = store
        self._now = now
        self._allowed_actor_ids = allowed_actor_ids

    def accept(self, signal_id: UUID, actor_id: str) -> None:
        """Record acceptance without implying execution."""
        self._authorize(actor_id)
        self._transition(signal_id, SignalStatus.ACCEPTED, actor_id)

    def reject(self, signal_id: UUID, actor_id: str) -> None:
        """Record rejection."""
        self._authorize(actor_id)
        self._transition(signal_id, SignalStatus.REJECTED, actor_id)

    def confirm_execution(
        self,
        signal_id: UUID,
        actor_id: str,
        entry_price: Decimal | None = None,
        volume: Decimal | None = None,
        broker_ticket: str | None = None,
    ) -> None:
        """Record a manual execution confirmation."""
        self._authorize(actor_id)
        record = self._transition(
            signal_id, SignalStatus.EXECUTION_CONFIRMED, actor_id
        )
        if record.execution is None:
            self._store.save(
                SignalRecord(
                    record.signal_id,
                    record.status,
                    record.expires_at,
                    ExecutionRecord(
                        actor_id,
                        self._now(),
                        entry_price,
                        volume,
                        broker_ticket,
                    ),
                    record.outcome,
                )
            )

    def report_closed(
        self,
        signal_id: UUID,
        actor_id: str,
        exit_price: Decimal | None = None,
        pnl: Decimal | None = None,
        r_multiple: Decimal | None = None,
        label: str | None = None,
    ) -> None:
        """Record a closed trade only with complete outcome data."""
        self._authorize(actor_id)
        if None in {exit_price, pnl, r_multiple} or not label:
            raise SignalLifecycleError("complete close outcome is required")
        assert exit_price is not None
        assert pnl is not None
        assert r_multiple is not None
        record = self._transition(signal_id, SignalStatus.CLOSED, actor_id)
        if record.outcome is None:
            self._store.save(
                SignalRecord(
                    record.signal_id,
                    record.status,
                    record.expires_at,
                    record.execution,
                    OutcomeRecord(
                        actor_id,
                        self._now(),
                        label,
                        exit_price,
                        pnl,
                        r_multiple,
                    ),
                )
            )

    def expire(self, signal_id: UUID) -> None:
        """Expire a signal that has passed its expiration time."""
        self._transition(signal_id, SignalStatus.EXPIRED, "system")

    def _transition(
        self, signal_id: UUID, target: SignalStatus, actor_id: str
    ) -> SignalRecord:
        del actor_id
        record = self._store.get(signal_id)
        if record.status == target:
            return record
        if record.status in {SignalStatus.SENT, SignalStatus.VALIDATED}:
            if self._now() >= record.expires_at and target != SignalStatus.EXPIRED:
                raise SignalLifecycleError("signal is expired")
        if target not in self._allowed[record.status]:
            raise SignalLifecycleError(
                f"transition {record.status.value}->{target.value} is not allowed"
            )
        updated = SignalRecord(
            record.signal_id,
            target,
            record.expires_at,
            record.execution,
            record.outcome,
        )
        self._store.save(updated)
        return updated

    def _authorize(self, actor_id: str) -> None:
        """Reject missing or non-configured actors before any state read."""
        if not actor_id.strip():
            raise SignalLifecycleError("actor identity is required")
        if (
            self._allowed_actor_ids is not None
            and actor_id not in self._allowed_actor_ids
        ):
            raise SignalLifecycleError("actor is not authorized")
