"""Read-only MCP facade tests."""

from typing import Any

import pytest

from app.mcp_server.schemas import MarketQuery
from app.mcp_server.services import (
    BearerTokenAuthorizer,
    MCPAuditEvent,
    ReadOnlyMCPFacade,
)


class FakeAuthorizer:
    def __init__(self) -> None:
        self.scopes: list[str] = []

    def require_scope(self, scope: str) -> None:
        self.scopes.append(scope)


class FakeService:
    def get_market_data(
        self, symbol: str, timeframe: str, limit: int
    ) -> dict[str, Any]:
        return {"symbol": symbol, "timeframe": timeframe, "limit": limit}

    def get_current_price(self, symbol: str) -> dict[str, Any]:
        return {"symbol": symbol}

    def get_indicators(self, symbol: str, timeframe: str, limit: int) -> dict[str, Any]:
        return {"symbol": symbol, "timeframe": timeframe, "limit": limit}

    def get_market_structure(self, symbol: str, timeframe: str) -> dict[str, Any]:
        return {"symbol": symbol, "timeframe": timeframe}

    def get_signal_history(self, symbol: str | None, limit: int) -> dict[str, Any]:
        return {"symbol": symbol, "limit": limit}

    def get_trade_performance(
        self, symbol: str | None, strategy: str | None
    ) -> dict[str, Any]:
        return {"symbol": symbol, "strategy": strategy}

    def get_risk_status(self, symbol: str | None) -> dict[str, Any]:
        return {"symbol": symbol}

    def get_strategy_stats(self, strategy: str | None) -> dict[str, Any]:
        return {"strategy": strategy}


class FakeAuditSink:
    def __init__(self) -> None:
        self.events: list[MCPAuditEvent] = []

    def record(self, event: MCPAuditEvent) -> None:
        self.events.append(event)


class DenyingAuthorizer:
    def require_scope(self, scope: str) -> None:
        raise PermissionError(f"denied: {scope}")


def test_market_query_bounds_inputs() -> None:
    query = MarketQuery(symbol="XAUUSD", timeframe="M15", limit=10)

    assert query.limit == 10
    with pytest.raises(ValueError):
        MarketQuery(symbol="XAUUSD", timeframe="M15", limit=0)


def test_facade_authorizes_and_delegates_without_sql_surface() -> None:
    authorizer = FakeAuthorizer()
    facade = ReadOnlyMCPFacade(FakeService(), authorizer)

    result = facade.get_market_data("XAUUSD", "M15", 10)

    assert result["symbol"] == "XAUUSD"
    assert authorizer.scopes == ["read:market"]


def test_bearer_authorizer_requires_token_and_scope() -> None:
    authorizer = BearerTokenAuthorizer(
        "expected", frozenset({"read:market"})
    )

    with pytest.raises(PermissionError, match="authentication required"):
        authorizer.require_scope("read:market")
    with pytest.raises(PermissionError, match="authentication failed"):
        authorizer.authenticate("wrong")

    authorizer.authenticate("expected")
    authorizer.require_scope("read:market")
    with pytest.raises(PermissionError, match="scope is not allowed"):
        authorizer.require_scope("read:risk")


def test_facade_audits_success_and_denial() -> None:
    sink = FakeAuditSink()
    facade = ReadOnlyMCPFacade(FakeService(), FakeAuthorizer(), sink)

    facade.get_current_price("XAUUSD")

    assert sink.events == [
        MCPAuditEvent("get_current_price", "read:market", "success")
    ]


def test_facade_audits_denied_call() -> None:
    sink = FakeAuditSink()
    facade = ReadOnlyMCPFacade(FakeService(), DenyingAuthorizer(), sink)

    with pytest.raises(PermissionError):
        facade.get_current_price("XAUUSD")

    assert sink.events == [
        MCPAuditEvent("get_current_price", "read:market", "denied")
    ]
