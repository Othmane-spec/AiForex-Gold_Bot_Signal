"""Dashboard API authorization and response tests."""

import logging

from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.config import get_settings
from app.main import app


def test_dashboard_requires_backend_token() -> None:
    response = TestClient(app).get("/api/dashboard/signals")

    assert response.status_code == 401
    assert response.json()["detail"] == "dashboard authentication required"


def test_dashboard_rejects_invalid_backend_token(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(
        settings,
        "dashboard_read_token",
        SecretStr("test-dashboard-token"),
    )

    response = TestClient(app).get(
        "/api/dashboard/signals",
        headers={"Authorization": "Bearer wrong-token"},
    )

    assert response.status_code == 401


def test_dashboard_performance_requires_backend_token() -> None:
    response = TestClient(app).get("/api/dashboard/performance")

    assert response.status_code == 401


def test_dashboard_logs_requires_backend_token() -> None:
    response = TestClient(app).get("/api/dashboard/logs")

    assert response.status_code == 401


def test_dashboard_logs_returns_recent_safe_entries(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(
        settings,
        "dashboard_read_token",
        SecretStr("test-dashboard-token"),
    )
    logging.getLogger("test.dashboard").info("dashboard log test event")

    response = TestClient(app).get(
        "/api/dashboard/logs?limit=10",
        headers={"Authorization": "Bearer test-dashboard-token"},
    )

    assert response.status_code == 200
    assert any(
        entry["message"] == "dashboard log test event" for entry in response.json()
    )


def test_dashboard_rejects_empty_or_non_bearer_authorization(monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(
        settings,
        "dashboard_read_token",
        SecretStr("test-dashboard-token"),
    )

    assert (
        TestClient(app)
        .get("/api/dashboard/signals", headers={"Authorization": "Bearer "})
        .status_code
        == 401
    )
    assert (
        TestClient(app)
        .get(
            "/api/dashboard/signals",
            headers={"Authorization": "Basic dGVzdDp0ZXN0"},
        )
        .status_code
        == 401
    )
