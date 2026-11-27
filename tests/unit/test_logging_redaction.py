"""Centralized log redaction tests."""

import json
import logging

from app.logging_config import (
    DashboardLogHandler,
    JsonFormatter,
    get_recent_logs,
    redact_secrets,
    register_secret_values,
)


def test_redact_secrets_masks_telegram_db_bearer_and_api_keys() -> None:
    raw = (
        "POST https://api.telegram.org/"
        "bot123456789:AAHfakeTokenValue1234567890/sendMessage "
        "db=postgresql+psycopg://postgres:SuperSecretPass99"
        "@db.example.com:5432/postgres "
        "Authorization: Bearer my-secret-bearer-token-value "
        "nvidia=nvapi-AbCdEfGhIjKlMnOpQrStUvWxYz "
        "openai=sk-proj-AbCdEfGhIjKlMnOpQrSt "
        "gemini=AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz123"
    )
    cleaned = redact_secrets(raw)

    assert "AAHfakeTokenValue1234567890" not in cleaned
    assert "SuperSecretPass99" not in cleaned
    assert "my-secret-bearer-token-value" not in cleaned
    assert "nvapi-AbCdEfGhIjKlMnOpQrStUvWxYz" not in cleaned
    assert "sk-proj-AbCdEfGhIjKlMnOpQrSt" not in cleaned
    assert "AIzaSyAbCdEfGhIjKlMnOpQrStUvWxYz123" not in cleaned
    assert "***REDACTED***" in cleaned


def test_register_secret_values_masks_custom_runtime_secrets() -> None:
    register_secret_values(["custom-runtime-secret-token-xyz"])
    cleaned = redact_secrets("leaked custom-runtime-secret-token-xyz here")

    assert "custom-runtime-secret-token-xyz" not in cleaned
    assert "***REDACTED***" in cleaned


def test_json_formatter_and_dashboard_handler_redact_messages_and_exceptions() -> None:
    formatter = JsonFormatter()
    handler = DashboardLogHandler()

    try:
        raise RuntimeError(
            "failed calling https://api.telegram.org/bot99887766:AAHanotherSecretTokenValue12345/getMe"
        )
    except RuntimeError:
        import sys

        record = logging.LogRecord(
            name="test.redaction",
            level=logging.ERROR,
            pathname=__file__,
            lineno=1,
            msg="auth failed with Bearer top-secret-token-999",
            args=(),
            exc_info=sys.exc_info(),
        )

    formatted = json.loads(formatter.format(record))
    assert "top-secret-token-999" not in formatted["message"]
    assert "AAHanotherSecretTokenValue12345" not in formatted["exception"]

    handler.emit(record)


def test_get_recent_logs_redacts_file_entries(tmp_path) -> None:
    log_file = tmp_path / "bot.log"
    entry = {
        "timestamp": "2026-11-26T00:00:00+00:00",
        "level": "ERROR",
        "logger": "test",
        "message": "failed nvapi-1234567890abcdef12345",
        "exception": "postgresql://user:SecretDbPwd@host/db",
    }
    log_file.write_text(json.dumps(entry) + "\n", encoding="utf-8")

    logs = get_recent_logs(limit=10, log_file=str(log_file))
    assert len(logs) == 1
    assert "nvapi-1234567890abcdef12345" not in logs[0]["message"]
    assert "SecretDbPwd" not in logs[0]["exception"]
