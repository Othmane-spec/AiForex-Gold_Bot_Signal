"""Health endpoint tests."""

from fastapi.testclient import TestClient

from app.main import app
from app.monitoring.health import DatabaseReadinessCheck, ReadinessChecker


def test_health_endpoint_returns_non_sensitive_status() -> None:
    response = TestClient(app).get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "environment": "development",
    }


def test_readiness_endpoint_fails_closed_without_database_url() -> None:
    checker = ReadinessChecker({"database": DatabaseReadinessCheck(None)})

    report = checker.check()

    assert not report.ready
    assert report.failures == ("database: database URL is not configured",)


def test_metrics_endpoint_returns_prometheus_payload() -> None:
    response = TestClient(app).get("/metrics")

    assert response.status_code == 200
    assert b"python_info" in response.content
