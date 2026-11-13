"""Monitoring and readiness tests."""

from typing import Any

from app.monitoring.alerts import AlertService
from app.monitoring.health import ReadinessChecker


class FakeSink:
    def __init__(self) -> None:
        self.alerts: list[Any] = []

    def send(self, alert: Any) -> None:
        self.alerts.append(alert)


class PassingCheck:
    def check(self) -> None:
        return None


class FailingCheck:
    def check(self) -> None:
        raise RuntimeError("offline")


def test_alert_service_emits_critical_data_alert() -> None:
    sink = FakeSink()

    AlertService(sink).data_unavailable("MT5 disconnected")

    assert sink.alerts[0].severity == "CRITICAL"
    assert sink.alerts[0].component == "market_data"


def test_readiness_is_fail_closed() -> None:
    report = ReadinessChecker(
        {"database": PassingCheck(), "mt5": FailingCheck()}
    ).check()

    assert not report.ready
    assert report.failures == ("mt5: offline",)


def test_alert_service_emits_mt5_and_stale_alerts() -> None:
    sink = FakeSink()
    alerts = AlertService(sink)

    alerts.mt5_disconnected("offline")
    alerts.data_stale("stale")

    assert [alert.component for alert in sink.alerts] == [
        "mt5",
        "market_data_freshness",
    ]
