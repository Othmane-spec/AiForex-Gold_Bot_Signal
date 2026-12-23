"""Pydantic schemas for safe AI inputs and outputs."""

from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class EntryZone(BaseModel):
    """Validated entry interval."""

    model_config = ConfigDict(frozen=True)

    min: Decimal
    max: Decimal

    @field_validator("min", "max", mode="before")
    @classmethod
    def _sanitize(cls, v: object) -> object:
        if isinstance(v, str) and v.strip().upper() in {
            "N/A",
            "NA",
            "NONE",
            "NULL",
            "-",
            "",
        }:
            return Decimal("0.0")
        if v is None:
            return Decimal("0.0")
        return v


class MarketContext(BaseModel):
    """Equivalent, credential-free context sent to each provider."""

    model_config = ConfigDict(frozen=True)

    symbol: str
    timeframe: Literal["M15"]
    h1_context: dict[str, str | float | None]
    m15_context: dict[str, str | float | None]
    current_bid: Decimal
    current_ask: Decimal
    strategy_version: str
    deterministic_setup: dict[str, Any] | None = None
    market_metrics: dict[str, Any] | None = None
    news_context: dict[str, Any] | None = None


class AIResponseSchema(BaseModel):
    """Strict provider response schema."""

    model_config = ConfigDict(frozen=True)

    symbol: str
    timeframe: Literal["M15"]
    direction: Literal["BUY", "SELL", "NEUTRAL"]
    market_bias: Literal["BULLISH", "BEARISH", "NEUTRAL"]
    trend_confirmation: bool
    structure_confirmation: bool
    entry_zone: EntryZone
    stop_loss: Decimal
    take_profit: Decimal
    confidence: float = Field(ge=0, le=1)
    reasoning: list[str] = Field(min_length=1)
    invalidation_conditions: list[str] = Field(min_length=1)
    decision: Literal["VALIDATE", "NO_TRADE"]

    @field_validator("stop_loss", "take_profit", mode="before")
    @classmethod
    def _sanitize_level(cls, v: object) -> object:
        if isinstance(v, str) and v.strip().upper() in {
            "N/A",
            "NA",
            "NONE",
            "NULL",
            "-",
            "",
        }:
            return Decimal("0.0")
        if v is None:
            return Decimal("0.0")
        return v
