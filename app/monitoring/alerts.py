"""Explicit operational alerting."""

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class Alert:
    """Operational alert payload."""

    severity: str
    component: str
    message: str


class AlertSink(Protocol):
    """Destination for operational alerts."""

    def send(self, alert: Alert) -> None:
        """Deliver an alert."""


class AlertService:
    """Emit alerts without swallowing sink failures."""

    def __init__(self, sink: AlertSink) -> None:
        self._sink = sink

    def data_unavailable(self, message: str) -> None:
        """Alert on unavailable market data."""
        self._sink.send(Alert("CRITICAL", "market_data", message))

    def mt5_disconnected(self, message: str) -> None:
        """Alert when the MT5 terminal cannot provide data."""
        self._sink.send(Alert("CRITICAL", "mt5", message))

    def data_stale(self, message: str) -> None:
        """Alert when completed market data is too old."""
        self._sink.send(Alert("HIGH", "market_data_freshness", message))

    def provider_failure(self, provider: str, message: str) -> None:
        """Alert on AI provider failure."""
        self._sink.send(Alert("HIGH", provider, message))

    def job_failure(self, job: str, message: str) -> None:
        """Alert on background job failure."""
        self._sink.send(Alert("HIGH", job, message))
