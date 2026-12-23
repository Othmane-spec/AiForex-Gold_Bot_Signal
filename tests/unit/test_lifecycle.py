"""Signal lifecycle tests."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from app.signals.lifecycle import SignalLifecycleService
from app.signals.state import SignalLifecycleError, SignalRecord, SignalStatus


class MemoryStore:
    def __init__(self, record: SignalRecord) -> None:
        self.record = record

    def get(self, signal_id: object) -> SignalRecord:
        return self.record

    def save(self, record: SignalRecord) -> None:
        self.record = record


def _service(
    status: SignalStatus = SignalStatus.SENT,
) -> tuple[SignalLifecycleService, MemoryStore]:
    signal_id = uuid4()
    store = MemoryStore(
        SignalRecord(signal_id, status, datetime.now(UTC) + timedelta(hours=1))
    )
    return SignalLifecycleService(store), store


def test_acceptance_does_not_confirm_execution() -> None:
    service, store = _service()

    service.accept(store.record.signal_id, "42")

    assert store.record.status == SignalStatus.ACCEPTED
    assert store.record.execution is None


def test_execution_and_closure_are_distinct_and_recorded() -> None:
    service, store = _service(SignalStatus.ACCEPTED)
    signal_id = store.record.signal_id

    service.confirm_execution(signal_id, "42", Decimal("2000"), Decimal("0.5"), "123")
    assert store.record.status == SignalStatus.EXECUTION_CONFIRMED
    assert store.record.execution is not None

    service.report_closed(
        signal_id, "42", Decimal("2010"), Decimal("50"), Decimal("2"), "WIN"
    )
    assert store.record.status == SignalStatus.CLOSE_REPORTED
    assert store.record.outcome is not None


def test_repeated_acceptance_is_idempotent() -> None:
    service, store = _service(SignalStatus.ACCEPTED)

    service.accept(store.record.signal_id, "42")

    assert store.record.status == SignalStatus.ACCEPTED


def test_expired_signal_cannot_be_accepted() -> None:
    signal_id = uuid4()
    store = MemoryStore(SignalRecord(signal_id, SignalStatus.SENT, datetime.now(UTC)))
    service = SignalLifecycleService(store)

    with pytest.raises(SignalLifecycleError, match="expired"):
        service.accept(signal_id, "42")
