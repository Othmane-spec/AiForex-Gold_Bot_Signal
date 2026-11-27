"""Configuration tests."""

import pytest
from pydantic import SecretStr, ValidationError

from app.config import Settings


def test_settings_normalize_environment_and_log_level() -> None:
    settings = Settings(environment=" TEST ", log_level="warning")

    assert settings.environment == "test"
    assert settings.log_level == "WARNING"


def test_settings_reject_invalid_log_level() -> None:
    with pytest.raises(ValidationError, match="log_level"):
        Settings(log_level="verbose")


def test_database_url_is_required_at_use_boundary(monkeypatch, tmp_path) -> None:
    # Ensure neither the environment variable nor the .env file supplies a URL.
    monkeypatch.delenv("BOT_DATABASE_URL", raising=False)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    # Point pydantic-settings to an empty .env so the real one is not read.
    empty_env = tmp_path / ".env"
    empty_env.write_text("")
    monkeypatch.chdir(tmp_path)
    settings = Settings()

    with pytest.raises(ValueError, match="BOT_DATABASE_URL"):
        settings.require_database_url()


def test_mt5_symbol_mappings_are_explicit() -> None:
    settings = Settings(mt5_symbol_mappings="XAUUSD=XAUUSDm")

    assert settings.get_mt5_symbol_mappings() == {"XAUUSD": "XAUUSDM"}


def test_settings_reject_non_xauusd_mappings() -> None:
    settings = Settings(mt5_symbol_mappings="XAUUSD=XAUUSDm,EURUSD=EURUSD")

    with pytest.raises(ValueError, match="only XAUUSD"):
        settings.get_mt5_symbol_mappings()


def test_news_status_defaults_fail_closed() -> None:
    assert Settings(_env_file=None).news_status == "UNAVAILABLE"
    assert Settings(news_status="blackout").news_status == "BLACKOUT"


def test_settings_parse_telegram_chat_ids_separately_from_admin_ids() -> None:
    settings = Settings(
        telegram_chat_ids="-1001234567890",
        telegram_allowed_user_ids="1884257545,987654321",
    )

    assert settings.telegram_chat_ids == (-1001234567890,)
    assert settings.telegram_allowed_user_ids == (1884257545, 987654321)


def test_auto_execution_is_strictly_forbidden() -> None:
    with pytest.raises(
        ValidationError, match="AUTOMATIC ORDER EXECUTION IS STRICTLY FORBIDDEN"
    ):
        Settings(enable_auto_execution=True)


def test_settings_reject_empty_dashboard_token() -> None:
    with pytest.raises(ValidationError, match="dashboard_read_token"):
        Settings(_env_file=None, dashboard_read_token=SecretStr("   "))


def test_settings_require_strong_token_in_production() -> None:
    with pytest.raises(ValidationError, match="dashboard_read_token"):
        Settings(_env_file=None, environment="production", dashboard_read_token=None)

    with pytest.raises(ValidationError, match="16 characters"):
        Settings(
            _env_file=None,
            environment="production",
            dashboard_read_token=SecretStr("short-token"),
        )


def test_settings_reject_non_https_nvidia_base_url() -> None:
    with pytest.raises(ValidationError, match="nvidia_base_url"):
        Settings(_env_file=None, nvidia_base_url="http://remote.example.com/v1")

    ok = Settings(_env_file=None, nvidia_base_url="http://127.0.0.1:8080/v1")
    assert ok.nvidia_base_url == "http://127.0.0.1:8080/v1"
