"""Authorized application-service boundary for MCP tools."""

import secrets
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol


class MCPAuthorizer(Protocol):
    """Authorization contract for MCP callers."""

    def require_scope(self, scope: str) -> None:
        """Raise when the caller lacks a required scope."""


@dataclass(frozen=True, slots=True)
class MCPAuditEvent:
    """Non-sensitive audit record for an MCP tool invocation."""

    tool: str
    scope: str
    outcome: str


class MCPAuditSink(Protocol):
    """Destination for MCP audit events."""

    def record(self, event: MCPAuditEvent) -> None:
        """Persist or forward an audit event."""


class BearerTokenAuthorizer:
    """Authenticate one configured bearer token and its allowed scopes."""

    def __init__(self, token: str, scopes: frozenset[str]) -> None:
        if not token:
            raise ValueError("MCP bearer token must not be empty")
        self._token = token
        self._scopes = scopes
        self._authenticated = False

    def authenticate(self, token: str) -> None:
        """Authenticate a caller token without revealing the expected value."""
        if not secrets.compare_digest(token, self._token):
            raise PermissionError("MCP authentication failed")
        self._authenticated = True

    def require_scope(self, scope: str) -> None:
        """Require authentication and an explicitly configured read scope."""
        if not self._authenticated:
            raise PermissionError("MCP authentication required")
        if scope not in self._scopes:
            raise PermissionError(f"MCP scope is not allowed: {scope}")


class ReadOnlyMarketService(Protocol):
    """Service methods exposed through the read-only MCP facade."""

    def get_market_data(
        self, symbol: str, timeframe: str, limit: int
    ) -> dict[str, Any]:
        """Return validated market data."""

    def get_current_price(self, symbol: str) -> dict[str, Any]:
        """Return a current validated price."""

    def get_indicators(self, symbol: str, timeframe: str, limit: int) -> dict[str, Any]:
        """Return calculated indicators."""

    def get_market_structure(self, symbol: str, timeframe: str) -> dict[str, Any]:
        """Return market structure."""

    def get_signal_history(self, symbol: str | None, limit: int) -> dict[str, Any]:
        """Return authorized signal history."""

    def get_trade_performance(
        self, symbol: str | None, strategy: str | None
    ) -> dict[str, Any]:
        """Return authorized trade performance."""

    def get_risk_status(self, symbol: str | None) -> dict[str, Any]:
        """Return current risk status."""

    def get_strategy_stats(self, strategy: str | None) -> dict[str, Any]:
        """Return strategy statistics."""


class ReadOnlyMCPFacade:
    """Scope-checking facade that exposes no persistence primitives."""

    def __init__(
        self,
        service: ReadOnlyMarketService,
        authorizer: MCPAuthorizer,
        audit_sink: MCPAuditSink | None = None,
    ) -> None:
        self._service = service
        self._authorizer = authorizer
        self._audit_sink = audit_sink

    def _invoke(
        self,
        tool: str,
        scope: str,
        operation: Callable[[], dict[str, Any]],
    ) -> dict[str, Any]:
        """Authorize, execute, and audit one read-only operation."""
        try:
            self._authorizer.require_scope(scope)
        except PermissionError:
            self._record_audit(tool, scope, "denied")
            raise
        try:
            result = operation()
        except RuntimeError:
            self._record_audit(tool, scope, "error")
            raise
        self._record_audit(tool, scope, "success")
        return result

    def _record_audit(self, tool: str, scope: str, outcome: str) -> None:
        if self._audit_sink is not None:
            self._audit_sink.record(MCPAuditEvent(tool, scope, outcome))

    def get_market_data(
        self, symbol: str, timeframe: str, limit: int
    ) -> dict[str, Any]:
        return self._invoke(
            "get_market_data",
            "read:market",
            lambda: self._service.get_market_data(symbol, timeframe, limit),
        )

    def get_current_price(self, symbol: str) -> dict[str, Any]:
        return self._invoke(
            "get_current_price",
            "read:market",
            lambda: self._service.get_current_price(symbol),
        )

    def get_indicators(self, symbol: str, timeframe: str, limit: int) -> dict[str, Any]:
        return self._invoke(
            "get_indicators",
            "read:analysis",
            lambda: self._service.get_indicators(symbol, timeframe, limit),
        )

    def get_market_structure(self, symbol: str, timeframe: str) -> dict[str, Any]:
        return self._invoke(
            "get_market_structure",
            "read:analysis",
            lambda: self._service.get_market_structure(symbol, timeframe),
        )

    def get_signal_history(self, symbol: str | None, limit: int) -> dict[str, Any]:
        return self._invoke(
            "get_signal_history",
            "read:history",
            lambda: self._service.get_signal_history(symbol, limit),
        )

    def get_trade_performance(
        self, symbol: str | None, strategy: str | None
    ) -> dict[str, Any]:
        return self._invoke(
            "get_trade_performance",
            "read:performance",
            lambda: self._service.get_trade_performance(symbol, strategy),
        )

    def get_risk_status(self, symbol: str | None) -> dict[str, Any]:
        return self._invoke(
            "get_risk_status",
            "read:risk",
            lambda: self._service.get_risk_status(symbol),
        )

    def get_strategy_stats(self, strategy: str | None) -> dict[str, Any]:
        return self._invoke(
            "get_strategy_stats",
            "read:performance",
            lambda: self._service.get_strategy_stats(strategy),
        )
