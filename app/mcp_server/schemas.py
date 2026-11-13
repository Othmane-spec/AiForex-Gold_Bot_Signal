"""MCP tool input schemas."""

from typing import Literal

from pydantic import BaseModel, Field


class MarketQuery(BaseModel):
    """Validated market-data query."""

    symbol: str = Field(min_length=1, max_length=32)
    timeframe: Literal["M15", "H1"] = "M15"
    limit: int = Field(default=100, ge=1, le=1000)


class SymbolQuery(BaseModel):
    """Validated single-symbol query."""

    symbol: str = Field(min_length=1, max_length=32)


class HistoryQuery(BaseModel):
    """Validated bounded history query."""

    symbol: str | None = Field(default=None, min_length=1, max_length=32)
    limit: int = Field(default=100, ge=1, le=1000)


class PerformanceQuery(BaseModel):
    """Validated performance query."""

    symbol: str | None = Field(default=None, min_length=1, max_length=32)
    strategy: str | None = Field(default=None, min_length=1, max_length=64)
