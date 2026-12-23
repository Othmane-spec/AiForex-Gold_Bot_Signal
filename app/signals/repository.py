"""Atomic signal aggregates, user assertions and scoped broker claims."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models.entities import PerformanceTrade, Signal, UserExecution
from app.performance.broker_history import VERSION, BrokerClaim, position_key, utc
from app.signals.state import (
    ExecutionRecord,
    LifecycleEvent,
    OutcomeRecord,
    SignalLifecycleError,
    SignalRecord,
    SignalStatus,
)


class SqlAlchemySignalStore:
    def __init__(self, session: Session) -> None:
        self._session = session

    def _execution(self, signal_id: UUID) -> UserExecution | None:
        rows = self._session.scalars(
            select(UserExecution).where(UserExecution.signal_id == signal_id)
        ).all()
        if len(rows) > 1:
            raise SignalLifecycleError(
                "multiple legacy executions require manual review"
            )
        return rows[0] if rows else None

    def get(self, signal_id: UUID) -> SignalRecord:
        model = self._session.get(Signal, signal_id, with_for_update=True)
        if model is None:
            raise SignalLifecycleError("signal not found")
        execution = self._execution(signal_id)
        report, closure = None, None
        if execution is not None:
            meta = execution.execution_metadata or {}
            if meta.get("execution_version") != VERSION:
                # Existing manual rows are frozen until separately approved review.
                raise SignalLifecycleError(
                    "legacy execution requires separate reconciliation review"
                )
            claim = BrokerClaim.from_json(meta["claim"]) if meta.get("claim") else None
            report = ExecutionRecord(
                execution.actor_id,
                datetime.fromisoformat(meta["reported_at"]),
                Decimal(meta["reported_entry_price"])
                if meta.get("reported_entry_price")
                else None,
                Decimal(meta["reported_volume"])
                if meta.get("reported_volume")
                else None,
                meta.get("reported_ticket"),
                claim,
            )
            raw = meta.get("close_report")
            if raw:
                closure = OutcomeRecord(
                    raw["actor_id"],
                    datetime.fromisoformat(raw["reported_at"]),
                    raw["label"],
                    Decimal(raw["exit_price"]),
                    Decimal(raw["pnl"]),
                    Decimal(raw["r_multiple"]),
                )
        events = tuple(
            LifecycleEvent(e["type"], e["actor_id"], datetime.fromisoformat(e["at"]))
            for e in (model.performance_metadata or {}).get("lifecycle_events", [])
        )
        return SignalRecord(
            model.id,
            SignalStatus(model.status),
            utc(model.expires_at),
            report,
            closure,
            utc(model.generated_at),
            events,
        )

    def save(self, record: SignalRecord) -> None:
        model = self._session.get(Signal, record.signal_id, with_for_update=True)
        if model is None:
            raise SignalLifecycleError("signal not found")
        execution = self._execution(record.signal_id)
        if (
            execution is not None
            and (execution.execution_metadata or {}).get("execution_version") != VERSION
        ):
            raise SignalLifecycleError("legacy execution requires separate review")
        old_perf = self._session.scalar(
            select(PerformanceTrade).where(
                PerformanceTrade.signal_id == record.signal_id,
                PerformanceTrade.source == "ACTUAL",
            )
        )
        if (
            old_perf is not None
            and (old_perf.performance_metadata or {}).get("reconciliation_version")
            != VERSION
        ):
            raise SignalLifecycleError("legacy performance requires separate review")
        r = record.execution
        if r is not None:
            key = (
                position_key(r.claim.account_key, r.claim.position_id)
                if r.claim
                else None
            )
            if key is not None:
                duplicate = self._session.scalar(
                    select(UserExecution.id).where(
                        UserExecution.broker_ticket == key,
                        UserExecution.signal_id != record.signal_id,
                    )
                )
                if duplicate is not None:
                    raise SignalLifecycleError("broker position already claimed")
            if execution is None:
                execution = UserExecution(
                    signal_id=record.signal_id,
                    actor_id=r.actor_id,
                    status="UNMATCHED",
                    execution_metadata={},
                )
                self._session.add(execution)
            old = execution.execution_metadata or {}
            meta = {
                **old,
                "execution_version": VERSION,
                "reported_at": utc(r.confirmed_at).isoformat(),
                "reported_entry_price": str(r.entry_price)
                if r.entry_price is not None
                else None,
                "reported_volume": str(r.volume) if r.volume is not None else None,
                "reported_ticket": r.broker_ticket,
                "claim": r.claim.to_json() if r.claim else None,
            }
            if record.outcome is not None:
                o = record.outcome
                meta["close_report"] = {
                    "actor_id": o.actor_id,
                    "reported_at": utc(o.closed_at).isoformat(),
                    "label": o.label,
                    "exit_price": str(o.exit_price),
                    "pnl": str(o.pnl),
                    "r_multiple": str(o.r_multiple),
                }
            execution.execution_metadata = meta
            # The scoped key reserves a user claim; no raw ticket is certified by it.
            if execution.status != "MATCHED_CLOSED":
                execution.broker_ticket = key
            self._session.flush()
            if old_perf is None:
                old_perf = PerformanceTrade(
                    signal_id=record.signal_id,
                    execution_id=execution.id,
                    source="ACTUAL",
                    status="UNMATCHED",
                    outcome="UNMATCHED",
                    performance_metadata={
                        "reconciliation_version": VERSION,
                        "match_status": "UNMATCHED",
                        "reason": "manual report; awaiting MT5 proof",
                    },
                )
                self._session.add(old_perf)
        model.status = record.status.value
        model.performance_metadata = {
            **(model.performance_metadata or {}),
            "lifecycle_events": [
                {"type": e.type, "actor_id": e.actor_id, "at": utc(e.at).isoformat()}
                for e in record.events
            ],
        }
        self._session.flush()


def expire_due_signals(session: Session, now: datetime) -> int:
    """Expire only newly versioned, unexecuted plans; leave legacy rows intact."""
    from app.signals.lifecycle import SignalLifecycleService

    rows = session.scalars(
        select(Signal)
        .where(
            Signal.status.in_(("VALIDATED", "SENT", "ACCEPTED")),
            Signal.expires_at <= utc(now),
        )
        .order_by(Signal.id)
        .with_for_update()
    ).all()
    service = SignalLifecycleService(
        SqlAlchemySignalStore(session), now=lambda: utc(now)
    )
    count = 0
    for signal in rows:
        meta = signal.performance_metadata or {}
        if (meta.get("simulation_plan") or {}).get(
            "version"
        ) != "causal-v2" and not meta.get("lifecycle_events"):
            continue
        if (
            session.scalar(
                select(UserExecution.id)
                .where(UserExecution.signal_id == signal.id)
                .limit(1)
            )
            is not None
        ):
            continue
        service.expire(signal.id)
        count += 1
    return count
