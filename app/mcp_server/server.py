"""Official MCP SDK server registration."""

# The optional MCP SDK has no bundled type stubs in the supported versions.
# The application-facing facade remains fully typed.
# mypy: disable-error-code=untyped-decorator

from typing import Any

from app.mcp_server.schemas import (
    HistoryQuery,
    MarketQuery,
    PerformanceQuery,
    SymbolQuery,
)
from app.mcp_server.services import ReadOnlyMCPFacade


def create_server(facade: ReadOnlyMCPFacade) -> Any:
    """Create an official FastMCP server with read-only tools."""
    try:
        from mcp.server.fastmcp import FastMCP  # type: ignore[import-not-found]
    except ImportError as exc:
        raise RuntimeError("mcp package is not installed") from exc

    server = FastMCP("ai-forex-gold-read-only")

    @server.tool()
    def get_market_data(query: MarketQuery) -> dict[str, Any]:
        """Read validated OHLC market data."""
        return facade.get_market_data(query.symbol, query.timeframe, query.limit)

    @server.tool()
    def get_current_price(query: SymbolQuery) -> dict[str, Any]:
        """Read the current validated bid/ask."""
        return facade.get_current_price(query.symbol)

    @server.tool()
    def get_indicators(query: MarketQuery) -> dict[str, Any]:
        """Read deterministic indicators."""
        return facade.get_indicators(query.symbol, query.timeframe, query.limit)

    @server.tool()
    def get_market_structure(query: MarketQuery) -> dict[str, Any]:
        """Read market structure."""
        return facade.get_market_structure(query.symbol, query.timeframe)

    @server.tool()
    def get_signal_history(query: HistoryQuery) -> dict[str, Any]:
        """Read signal history."""
        return facade.get_signal_history(query.symbol, query.limit)

    @server.tool()
    def get_trade_performance(query: PerformanceQuery) -> dict[str, Any]:
        """Read trade performance."""
        return facade.get_trade_performance(query.symbol, query.strategy)

    @server.tool()
    def get_risk_status(query: SymbolQuery | None = None) -> dict[str, Any]:
        """Read current risk status."""
        return facade.get_risk_status(query.symbol if query else None)

    @server.tool()
    def get_strategy_stats(strategy: str | None = None) -> dict[str, Any]:
        """Read strategy statistics."""
        return facade.get_strategy_stats(strategy)

    return server
