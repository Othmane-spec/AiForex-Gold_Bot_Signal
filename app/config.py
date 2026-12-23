"""Application configuration and environment validation."""

from datetime import datetime
from decimal import Decimal
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Validated application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_prefix="BOT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "AI Forex & Gold Trading Bot"
    environment: str = "development"
    log_level: str = "INFO"
    log_file: str = "logs/bot.log"
    api_host: str = "127.0.0.1"
    api_port: Annotated[int, Field(ge=1, le=65535)] = 8000

    database_url: str | None = None
    mt5_path: str | None = None
    mt5_broker_utc_offset_hours: Annotated[int | None, Field(ge=-12, le=14)] = None
    mt5_deal_clock_account_key: str | None = None
    mt5_deal_clock_offset_hours: Annotated[int | None, Field(ge=-12, le=14)] = None
    mt5_deal_clock_valid_from: datetime | None = None
    mt5_deal_clock_valid_until: datetime | None = None
    mt5_deal_clock_proof: str | None = None
    mt5_symbol_mappings: str = "XAUUSD=XAUUSD"
    max_spread_ticks: dict[str, Annotated[Decimal, Field(gt=0)]] = {
        "XAUUSD": Decimal("60"),
    }
    activation_tolerance_ticks: dict[str, Annotated[Decimal, Field(ge=0)]] = {
        "XAUUSD": Decimal("500"),
    }
    risk_per_trade: Annotated[Decimal, Field(gt=0, le=Decimal("0.05"))] = Decimal(
        "0.005"
    )
    max_risk_per_trade: Annotated[Decimal, Field(gt=0, le=Decimal("0.10"))] = Decimal(
        "0.01"
    )
    min_risk_reward: Annotated[Decimal, Field(gt=0, le=Decimal("10"))] = Decimal("2.0")
    risk_rr_basis: Literal["NET_WEIGHTED"] = "NET_WEIGHTED"
    max_daily_risk_budget: Annotated[Decimal, Field(gt=0, le=1)] = Decimal("0.02")
    max_consecutive_losses: Annotated[int, Field(gt=0)] = 3
    risk_cooldown_minutes: Annotated[int, Field(gt=0)] = 30
    max_simultaneous_trades: Annotated[int, Field(ge=1, le=10)] = 2
    max_daily_drawdown: Annotated[Decimal, Field(gt=0, le=Decimal("0.20"))] = Decimal(
        "0.02"
    )
    strategy_enabled_names: str = "EMA_PULLBACK,BREAKOUT_RETEST"
    strategy_min_sl_atr_multiple: Annotated[Decimal, Field(ge=0, le=Decimal("10"))] = (
        Decimal("1.2")
    )
    strategy_min_h1_adx: Annotated[float, Field(ge=0, le=100)] = 20.0
    tp_breakeven_mode: str = "TP2"
    signal_expiry_minutes: Annotated[int, Field(ge=5, le=240)] = 45
    dashboard_admin_token: SecretStr | None = None
    market_data_lookback_candles: Annotated[int, Field(ge=2, le=5000)] = 200
    # Explicit lower bound of the independently qualified XAUUSD UTC history.
    # Unset until approved; never automatically promote the empirical replay lot.
    market_data_ema200_qualified_since_utc: datetime | None = None
    market_data_scheduler_poll_seconds: Annotated[float, Field(gt=0, le=60)] = 1.0
    market_data_max_tick_age_seconds: Annotated[int, Field(ge=5, le=3600)] = 120
    market_data_decision_window_seconds: Annotated[int, Field(ge=20, le=899)] = 180
    risk_commission_per_lot: Annotated[Decimal, Field(ge=0, le=500)] = Decimal("7.0")
    simulation_capital_usd: Annotated[Decimal, Field(gt=0)] = Decimal("100000")
    simulation_risk_fraction: Annotated[Decimal, Field(gt=0, le=1)] = Decimal("0.005")
    risk_slippage_points: Annotated[Decimal, Field(ge=0, le=50)] = Decimal("0.20")
    news_status: str = Field(
        default="UNAVAILABLE",
        validation_alias=AliasChoices("NEWS_STATUS", "BOT_NEWS_STATUS"),
    )
    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    ai_primary_provider: str = Field(
        default="nvidia",
        validation_alias=AliasChoices("AI_PRIMARY_PROVIDER", "BOT_AI_PRIMARY_PROVIDER"),
    )
    ai_fallback_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("AI_FALLBACK_ENABLED", "BOT_AI_FALLBACK_ENABLED"),
    )
    ai_fallback_provider: str = Field(
        default="openai",
        validation_alias=AliasChoices(
            "AI_FALLBACK_PROVIDER", "BOT_AI_FALLBACK_PROVIDER"
        ),
    )
    nvidia_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("NVIDIA_API_KEY", "BOT_NVIDIA_API_KEY"),
    )
    nvidia_base_url: str = Field(
        default="https://integrate.api.nvidia.com/v1",
        validation_alias=AliasChoices("NVIDIA_BASE_URL", "BOT_NVIDIA_BASE_URL"),
    )
    nvidia_model_a: str = Field(
        default="mistralai/mistral-large-4-1t-a52b",
        validation_alias=AliasChoices("NVIDIA_MODEL_A", "BOT_NVIDIA_MODEL_A"),
    )
    nvidia_model_b: str = Field(
        default="nvidia/nemotron-3.5-super-vl-120b-a12b",
        validation_alias=AliasChoices("NVIDIA_MODEL_B", "BOT_NVIDIA_MODEL_B"),
    )
    openai_fallback_model: str | None = Field(
        default=None,
        validation_alias=AliasChoices(
            "OPENAI_FALLBACK_MODEL", "BOT_OPENAI_FALLBACK_MODEL"
        ),
    )
    ai_deterministic_only: bool = False
    ai_shadow_mode: bool = False
    ai_require_two_analyses: bool = Field(
        default=True,
        validation_alias=AliasChoices(
            "AI_REQUIRE_TWO_ANALYSES", "BOT_AI_REQUIRE_TWO_ANALYSES"
        ),
    )
    ai_allow_single_model: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "AI_ALLOW_SINGLE_MODEL", "BOT_AI_ALLOW_SINGLE_MODEL"
        ),
    )
    ai_timeout_seconds: Annotated[
        float,
        Field(
            default=45.0,
            gt=0,
            le=120,
            validation_alias=AliasChoices(
                "BOT_AI_TIMEOUT_SECONDS", "AI_TIMEOUT_SECONDS"
            ),
        ),
    ] = 45.0
    ai_max_retries: Annotated[
        int,
        Field(
            default=1,
            ge=0,
            le=5,
            validation_alias=AliasChoices("BOT_AI_MAX_RETRIES", "AI_MAX_RETRIES"),
        ),
    ] = 1
    ai_retry_delay_seconds: Annotated[
        float,
        Field(
            default=0.5,
            ge=0,
            le=10,
            validation_alias=AliasChoices(
                "BOT_AI_RETRY_DELAY_SECONDS", "AI_RETRY_DELAY_SECONDS"
            ),
        ),
    ] = 0.5
    ai_requests_per_minute: Annotated[int, Field(gt=0, le=600)] = 60
    enable_auto_execution: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "ENABLE_AUTO_EXECUTION", "BOT_ENABLE_AUTO_EXECUTION"
        ),
    )
    gemini_api_key: SecretStr | None = None
    telegram_bot_token: SecretStr | None = None
    telegram_allowed_user_ids: Annotated[tuple[int, ...], NoDecode] = ()
    telegram_chat_ids: Annotated[tuple[int, ...], NoDecode] = ()
    telegram_timezone: str = Field(
        default="Africa/Casablanca",
        validation_alias=AliasChoices("TELEGRAM_TIMEZONE", "BOT_TELEGRAM_TIMEZONE"),
    )
    telegram_daily_report_time: str = Field(
        default="22:00",
        validation_alias=AliasChoices(
            "TELEGRAM_DAILY_REPORT_TIME", "BOT_TELEGRAM_DAILY_REPORT_TIME"
        ),
    )
    telegram_weekly_report_day: str = Field(
        default="FRIDAY",
        validation_alias=AliasChoices(
            "TELEGRAM_WEEKLY_REPORT_DAY", "BOT_TELEGRAM_WEEKLY_REPORT_DAY"
        ),
    )
    telegram_weekly_report_time: str = Field(
        default="22:05",
        validation_alias=AliasChoices(
            "TELEGRAM_WEEKLY_REPORT_TIME", "BOT_TELEGRAM_WEEKLY_REPORT_TIME"
        ),
    )
    telegram_logo_path: str | None = Field(
        default=None,
        validation_alias=AliasChoices("TELEGRAM_LOGO_PATH", "BOT_TELEGRAM_LOGO_PATH"),
    )
    telegram_language: str = Field(
        default="en",
        validation_alias=AliasChoices("TELEGRAM_LANGUAGE", "BOT_TELEGRAM_LANGUAGE"),
    )
    telegram_rate_limit_per_second: Annotated[float, Field(gt=0, le=30)] = 20.0
    dashboard_read_token: SecretStr | None = None

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: object) -> object:
        """Treat blank database URLs as unset so require_database_url fails cleanly."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("nvidia_base_url")
    @classmethod
    def validate_nvidia_base_url(cls, value: str) -> str:
        """Require HTTPS for remote AI provider endpoints."""
        normalized = value.strip().rstrip("/")
        if normalized.startswith("https://"):
            return normalized
        if normalized.startswith(("http://localhost", "http://127.0.0.1")):
            return normalized
        raise ValueError("nvidia_base_url must use https://")

    @field_validator("dashboard_read_token")
    @classmethod
    def validate_dashboard_read_token(cls, value: SecretStr | None) -> SecretStr | None:
        """Reject empty or whitespace-only dashboard tokens."""
        if value is not None and not value.get_secret_value().strip():
            raise ValueError("dashboard_read_token must not be empty")
        return value

    @model_validator(mode="after")
    def validate_production_security(self) -> "Settings":
        """Enforce stronger token requirements in staging and production."""
        if self.dashboard_admin_token and self.dashboard_admin_token.get_secret_value():
            admin = self.dashboard_admin_token.get_secret_value().strip()
            if len(admin) < 16:
                raise ValueError("dashboard_admin_token must contain 16 characters")
            if self.dashboard_read_token and (
                admin == self.dashboard_read_token.get_secret_value().strip()
            ):
                raise ValueError("dashboard admin and read tokens must differ")
        if self.environment in {"production", "staging"}:
            if self.dashboard_read_token is None:
                raise ValueError(
                    "dashboard_read_token is required in staging and production"
                )
            if len(self.dashboard_read_token.get_secret_value().strip()) < 16:
                raise ValueError(
                    "dashboard_read_token must be at least 16 characters "
                    "in staging and production"
                )
        return self

    @field_validator("enable_auto_execution")
    @classmethod
    def reject_auto_execution(cls, value: bool) -> bool:
        """Enforce the strict safety invariant against auto-execution."""
        if value:
            raise ValueError(
                "AUTOMATIC ORDER EXECUTION IS STRICTLY FORBIDDEN "
                "BY SYSTEM SAFETY POLICY"
            )
        return False

    @field_validator("environment")
    @classmethod
    def validate_environment(cls, value: str) -> str:
        """Reject empty deployment environment names."""
        normalized = value.strip().lower()
        if not normalized:
            raise ValueError("environment must not be empty")
        return normalized

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        """Accept only standard logging levels."""
        normalized = value.strip().upper()
        valid_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if normalized not in valid_levels:
            raise ValueError(f"log_level must be one of {sorted(valid_levels)}")
        return normalized

    @field_validator("tp_breakeven_mode")
    @classmethod
    def validate_tp_breakeven_mode(cls, value: str) -> str:
        """Accept only explicit breakeven trigger modes."""
        normalized = value.strip().upper()
        valid_modes = {"TP1", "TP2", "NONE"}
        if normalized not in valid_modes:
            raise ValueError(f"tp_breakeven_mode must be one of {sorted(valid_modes)}")
        return normalized

    @field_validator("news_status")
    @classmethod
    def validate_news_status(cls, value: str) -> str:
        """Accept only explicit, fail-closed news states."""
        normalized = value.strip().upper()
        valid_states = {"CLEAR", "BLOCKED", "BLACKOUT", "UNAVAILABLE"}
        if normalized not in valid_states:
            raise ValueError(f"news_status must be one of {sorted(valid_states)}")
        return normalized

    @field_validator("telegram_allowed_user_ids", "telegram_chat_ids", mode="before")
    @classmethod
    def normalize_telegram_user_ids(cls, value: object) -> object:
        """Accept one Telegram user ID or a comma-separated list."""
        if isinstance(value, int):
            return (value,)
        if isinstance(value, str):
            values = tuple(
                int(item.strip()) for item in value.split(",") if item.strip()
            )
            return values
        return value

    def require_database_url(self) -> str:
        """Return the database URL or raise a clear configuration error."""
        if not self.database_url:
            raise ValueError("BOT_DATABASE_URL is required for database operations")
        return self.database_url

    def get_enabled_strategies(self) -> frozenset[str]:
        """Parse the comma-separated list of enabled sub-strategies."""
        names = frozenset(
            item.strip().upper()
            for item in self.strategy_enabled_names.split(",")
            if item.strip()
        )
        if not names:
            raise ValueError("BOT_STRATEGY_ENABLED_NAMES must not be empty")
        return names

    def get_mt5_symbol_mappings(self) -> dict[str, str]:
        """Parse explicit canonical-to-broker MT5 symbol mappings."""
        mappings: dict[str, str] = {}
        for item in self.mt5_symbol_mappings.split(","):
            pair = item.strip()
            if not pair:
                continue
            parts = pair.split("=", 1)
            if len(parts) != 2 or not all(part.strip() for part in parts):
                raise ValueError(
                    "BOT_MT5_SYMBOL_MAPPINGS must use CANONICAL=BROKER pairs"
                )
            canonical, broker = (part.strip().upper() for part in parts)
            if canonical in mappings or broker in mappings.values():
                raise ValueError("MT5 symbol mappings must be one-to-one")
            mappings[canonical] = broker
        if not mappings:
            raise ValueError("BOT_MT5_SYMBOL_MAPPINGS must not be empty")
        if set(mappings) != {"XAUUSD"}:
            raise ValueError("only XAUUSD is supported by this application")
        return mappings


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide validated settings instance."""
    return Settings()
