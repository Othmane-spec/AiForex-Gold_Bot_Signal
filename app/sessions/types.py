"""Typed values produced by the XAUUSD trading-session engine."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum


class SessionKind(StrEnum):
    """Supported market sessions."""

    ASIAN = "ASIAN"
    LONDON = "LONDON"
    NEW_YORK = "NEW_YORK"
    LONDON_NEW_YORK_OVERLAP = "LONDON_NEW_YORK_OVERLAP"
    CLOSED = "CLOSED"


@dataclass(frozen=True, slots=True)
class SessionWindow:
    """A timezone-aware session interval."""

    kind: SessionKind
    starts_at: datetime
    ends_at: datetime
    timezone: str

    def contains(self, timestamp: datetime) -> bool:
        """Return whether a timestamp is inside the half-open interval."""
        return self.starts_at <= timestamp < self.ends_at


@dataclass(frozen=True, slots=True)
class SessionMetrics:
    """Range and volatility metrics for one session."""

    session: SessionKind
    high: Decimal | None = None
    low: Decimal | None = None
    open: Decimal | None = None
    range_points: Decimal | None = None
    atr: Decimal | None = None
    equal_highs: tuple[Decimal, ...] = ()
    equal_lows: tuple[Decimal, ...] = ()
    compressed: bool = False


@dataclass(frozen=True, slots=True)
class SessionSweepEvent:
    """A wick through a session boundary followed by a close inside it."""

    session: SessionKind
    direction: str
    level: Decimal
    extreme: Decimal
    occurred_at: datetime


@dataclass(frozen=True, slots=True)
class SessionContext:
    """Current session and the available session-derived market context."""

    timestamp: datetime
    current_session: SessionKind
    windows: tuple[SessionWindow, ...] = ()
    metrics: tuple[SessionMetrics, ...] = ()
    sweeps: tuple[SessionSweepEvent, ...] = ()
    news_blackout: bool = False

    def metrics_for(self, session: SessionKind) -> SessionMetrics | None:
        """Return metrics for a session, if available."""
        return next((item for item in self.metrics if item.session == session), None)
