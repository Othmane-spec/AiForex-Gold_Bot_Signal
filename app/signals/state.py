"""Signal lifecycle state and durable record contracts."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from app.performance.broker_history import BrokerClaim


class SignalStatus(StrEnum):
    """Allowed durable signal states."""

    CANDIDATE = "CANDIDATE"
    VALIDATED = "VALIDATED"
    SENT = "SENT"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    EXECUTION_CONFIRMED = "EXECUTION_CONFIRMED"
    CLOSE_REPORTED = "CLOSE_REPORTED"
    CLOSED = "CLOSED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True, slots=True)
class ExecutionRecord:
    """Manual execution confirmation."""

    actor_id: str
    confirmed_at: datetime
    entry_price: Decimal | None = None
    volume: Decimal | None = None
    broker_ticket: str | None = None
    claim: BrokerClaim | None = None


@dataclass(frozen=True, slots=True)
class LifecycleEvent:
    type: str
    actor_id: str
    at: datetime


@dataclass(frozen=True, slots=True)
class OutcomeRecord:
    """Manual trade closure outcome."""

    actor_id: str
    closed_at: datetime
    label: str
    exit_price: Decimal
    pnl: Decimal
    r_multiple: Decimal


@dataclass(frozen=True, slots=True)
class SignalRecord:
    """Lifecycle aggregate loaded from a durable store."""

    signal_id: UUID
    status: SignalStatus
    expires_at: datetime
    execution: ExecutionRecord | None = None
    outcome: OutcomeRecord | None = None
    generated_at: datetime | None = None
    events: tuple[LifecycleEvent, ...] = ()


class SignalLifecycleError(RuntimeError):
    """Raised when a requested lifecycle transition is invalid."""


class SignalStore(Protocol):
    """Persistence contract for atomic lifecycle updates."""

    def get(self, signal_id: UUID) -> SignalRecord:
        """Load a signal aggregate or raise if absent."""

    def save(self, record: SignalRecord) -> None:
        """Persist a state transition atomically."""
