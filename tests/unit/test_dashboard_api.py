"""Dashboard API authorization and response tests."""

import logging
from unittest.mock import Mock

from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database.models.base import Base
from app.database.models.entities import NotificationPreference
from app.main import app


def test_dashboard_requires_backend_token() -> None:
    response = TestClient(app).get("/api/dashboard/signals")

    assert response.status_code == 401
    assert response.json()["detail"] == "dashboard authentication required"


def test_notification_admin_permission_and_read_only_defaults(monkeypatch, tmp_path):
    settings = get_settings()
    read_token = "isolated-dashboard-read"
    admin_token = "isolated-dashboard-admin"
    monkeypatch.setattr(settings, "dashboard_read_token", SecretStr(read_token))
    monkeypatch.setattr(settings, "dashboard_admin_token", SecretStr(admin_token))
    monkeypatch.setattr(settings, "telegram_bot_token", SecretStr("fake-test-token"))
    monkeypatch.setattr(settings, "telegram_chat_ids", (42,))
    sender = Mock(spec=["send_message"])
    sender.send_message.return_value = 123
    monkeypatch.setattr("app.api.dashboard.HttpTelegramSender", lambda _: sender)
    engine = create_engine(f"sqlite:///{tmp_path / 'notifications.db'}")
    Base.metadata.create_all(engine)
    monkeypatch.setattr("app.api.dashboard._dashboard_session", lambda: Session(engine))
    client = TestClient(app)
    url = "/api/dashboard/notifications/settings"
    read_headers = {"Authorization": f"Bearer {read_token}"}
    admin_headers = {"Authorization": f"Bearer {admin_token}"}

    assert client.get(url, headers=read_headers).status_code == 200
    with Session(engine) as session:
        assert session.scalar(select(func.count(NotificationPreference.id))) == 0
    assert client.put(url, headers=read_headers, json={}).status_code == 403
    test_url = "/api/dashboard/notifications/test"
    assert client.post(test_url, headers=read_headers).status_code == 403
    assert client.put(url, headers=admin_headers, json={"language": "fr"}).json()[
        "language"
    ] == "fr"
    response = client.post(test_url, headers=admin_headers)
    assert response.status_code == 200
    assert response.json()["sent"] == 1
    sender.send_message.assert_called_once()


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
