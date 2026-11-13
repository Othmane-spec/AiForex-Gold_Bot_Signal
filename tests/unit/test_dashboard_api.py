"""Dashboard API authorization and response tests."""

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
