"""Transactional lifecycle: user reports are distinct from broker proof."""

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from app.performance.broker_history import BrokerClaim, utc
from app.signals.state import (
    ExecutionRecord,
    LifecycleEvent,
    OutcomeRecord,
    SignalLifecycleError,
    SignalRecord,
    SignalStatus,
    SignalStore,
)


class SignalLifecycleService:
    def __init__(
        self,
        store: SignalStore,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        allowed_actor_ids: frozenset[str] | None = None,
    ) -> None:
        self._store, self._now, self._allowed_actor_ids = store, now, allowed_actor_ids

    def _load(self, signal_id: UUID, actor_id: str) -> SignalRecord:
        self._authorize(actor_id)
        record = self._store.get(signal_id)
        owner = next((e.actor_id for e in record.events if e.type == "ACCEPTED"), None)
        if owner is None and record.execution is not None:
            owner = record.execution.actor_id
        if owner is not None and owner != actor_id:
            raise SignalLifecycleError("signal owned by another actor")
        return record

    def _save(
        self, record: SignalRecord, actor: str, event: str, **changes: object
    ) -> None:
        # Each operation saves its aggregate and event once in the same transaction.
        event_row = LifecycleEvent(event, actor, utc(self._now()))
        self._store.save(replace(record, events=(*record.events, event_row), **changes))  # type: ignore[arg-type]

    def _active(self, record: SignalRecord) -> None:
        if utc(self._now()) >= utc(record.expires_at):
            raise SignalLifecycleError("signal is expired")

    def _state(self, record: SignalRecord, allowed: set[SignalStatus]) -> None:
        if record.status not in allowed:
            raise SignalLifecycleError(f"invalid transition from {record.status.value}")

    def accept(self, signal_id: UUID, actor_id: str) -> None:
        record = self._load(signal_id, actor_id)
        if record.status == SignalStatus.ACCEPTED:
            return
        self._state(record, {SignalStatus.SENT})
        self._active(record)
        self._save(record, actor_id, "ACCEPTED", status=SignalStatus.ACCEPTED)

    def reject(self, signal_id: UUID, actor_id: str) -> None:
        record = self._load(signal_id, actor_id)
        if record.status == SignalStatus.REJECTED:
            return
        self._state(record, {SignalStatus.SENT})
        self._active(record)
        self._save(record, actor_id, "REJECTED", status=SignalStatus.REJECTED)

    def cancel(self, signal_id: UUID, actor_id: str) -> None:
        record = self._load(signal_id, actor_id)
        if record.status == SignalStatus.CANCELLED:
            return
        self._state(
            record, {SignalStatus.VALIDATED, SignalStatus.SENT, SignalStatus.ACCEPTED}
        )
        self._active(record)
        self._save(record, actor_id, "CANCELLED", status=SignalStatus.CANCELLED)

    def confirm_execution(
        self,
        signal_id: UUID,
        actor_id: str,
        entry_price: Decimal | None = None,
        volume: Decimal | None = None,
        broker_ticket: str | None = None,
    ) -> None:
        """Record the user's assertion only. No verified open position yet."""
        record = self._load(signal_id, actor_id)
        if any(
            v is not None and (not v.is_finite() or v <= 0)
            for v in (entry_price, volume)
        ):
            raise SignalLifecycleError("entry price and volume must be positive")
        if record.execution is not None:
            old = record.execution
            if any(
                new is not None and new != existing
                for new, existing in (
                    (entry_price, old.entry_price),
                    (volume, old.volume),
                    (broker_ticket, old.broker_ticket),
                )
            ):
                raise SignalLifecycleError("conflicting repeat execution report")
            return
        self._state(record, {SignalStatus.ACCEPTED})
        self._active(record)
        self._save(
            record,
            actor_id,
            "EXECUTION_REPORTED",
            status=SignalStatus.EXECUTION_CONFIRMED,
            execution=ExecutionRecord(
                actor_id, utc(self._now()), entry_price, volume, broker_ticket
            ),
        )

    def bind_execution(
        self, signal_id: UUID, actor_id: str, claim: BrokerClaim
    ) -> None:
        record = self._load(signal_id, actor_id)
        claim.validate()
        if record.generated_at is None or not utc(record.generated_at) <= utc(
            claim.opened_at
        ) < utc(record.expires_at):
            raise SignalLifecycleError("claimed opening outside signal validity")
        if utc(claim.opened_at) > utc(self._now()):
            raise SignalLifecycleError("claimed opening is in the future")
        self._state(
            record,
            {
                SignalStatus.ACCEPTED,
                SignalStatus.EXECUTION_CONFIRMED,
                SignalStatus.CLOSE_REPORTED,
            },
        )
        execution = record.execution
        if execution and execution.claim:
            if execution.claim != claim:
                raise SignalLifecycleError("conflicting broker position claim")
            return
        if execution and (
            (
                execution.entry_price is not None
                and execution.entry_price != claim.entry_price
            )
            or (execution.volume is not None and execution.volume != claim.volume)
        ):
            raise SignalLifecycleError("claim differs from earlier execution report")
        bound = ExecutionRecord(
            actor_id,
            execution.confirmed_at if execution else utc(self._now()),
            claim.entry_price,
            claim.volume,
            execution.broker_ticket if execution else None,
            claim,
        )
        self._save(
            record,
            actor_id,
            "BROKER_POSITION_CLAIMED",
            status=SignalStatus.EXECUTION_CONFIRMED
            if record.status == SignalStatus.ACCEPTED
            else record.status,
            execution=bound,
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
        record = self._load(signal_id, actor_id)
        if exit_price is None or pnl is None or r_multiple is None or not label:
            raise SignalLifecycleError("complete close report is required")
        if (
            not all(v.is_finite() for v in (exit_price, pnl, r_multiple))
            or exit_price <= 0
        ):
            raise SignalLifecycleError("invalid close report")
        normalized = label.strip().upper().replace(" ", "_")
        expected = "WIN" if pnl > 0 else "LOSS" if pnl < 0 else "BREAK_EVEN"
        if (
            normalized != expected
            or (pnl > 0) != (r_multiple > 0)
            or (pnl < 0) != (r_multiple < 0)
        ):
            raise SignalLifecycleError("inconsistent PnL, R and label")
        if record.outcome:
            o = record.outcome
            if (o.exit_price, o.pnl, o.r_multiple, o.label) != (
                exit_price,
                pnl,
                r_multiple,
                normalized,
            ):
                raise SignalLifecycleError("conflicting repeat close report")
            return
        self._state(record, {SignalStatus.EXECUTION_CONFIRMED})
        if record.execution is None:
            raise SignalLifecycleError("closure needs an execution report")
        self._save(
            record,
            actor_id,
            "CLOSE_REPORTED",
            status=SignalStatus.CLOSE_REPORTED,
            outcome=OutcomeRecord(
                actor_id, utc(self._now()), normalized, exit_price, pnl, r_multiple
            ),
        )

    def expire(self, signal_id: UUID) -> None:
        record = self._store.get(signal_id)
        if record.status == SignalStatus.EXPIRED:
            return
        self._state(
            record, {SignalStatus.VALIDATED, SignalStatus.SENT, SignalStatus.ACCEPTED}
        )
        if utc(self._now()) < utc(record.expires_at):
            raise SignalLifecycleError("expiry not reached")
        self._save(record, "system", "EXPIRED", status=SignalStatus.EXPIRED)

    def _authorize(self, actor_id: str) -> None:
        if not actor_id.strip() or (
            self._allowed_actor_ids is not None
            and actor_id not in self._allowed_actor_ids
        ):
            raise SignalLifecycleError("actor is not authorized")
