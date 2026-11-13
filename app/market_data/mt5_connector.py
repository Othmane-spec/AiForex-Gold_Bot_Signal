"""MT5 adapter boundary with lazy vendor-package loading."""

import importlib
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Protocol, cast

from app.market_data.errors import MT5ConnectionError
from app.market_data.types import AccountSnapshot, SymbolSpecification, Tick


class MT5Gateway(Protocol):
    """Minimal broker gateway required by market-data services."""

    def ensure_connected(self) -> None:
        """Ensure the terminal is initialized."""

    def get_ticks(self, symbol: str, start: datetime, end: datetime) -> Sequence[Any]:
        """Retrieve raw ticks for a broker symbol."""

    def get_rates(
        self, symbol: str, timeframe: str, start: datetime, end: datetime
    ) -> Sequence[Any]:
        """Retrieve raw candle rows for a broker symbol."""

    def get_tick(self, symbol: str) -> Tick:
        """Retrieve and normalize the current tick."""

    def get_symbol_specification(self, symbol: str) -> SymbolSpecification:
        """Retrieve broker contract metadata."""

    def get_account_snapshot(self) -> AccountSnapshot:
        """Retrieve account state needed by risk controls."""


class MetaTrader5Connector:
    """Concrete adapter around the MetaTrader5 Python package."""

    def __init__(self, terminal_path: str | None = None) -> None:
        self._terminal_path = terminal_path
        self._mt5: Any | None = None

    def ensure_connected(self) -> None:
        """Load and initialize MT5, raising an explicit connection error."""
        if self._mt5 is None:
            try:
                mt5 = importlib.import_module("MetaTrader5")
            except ImportError as exc:
                raise MT5ConnectionError(
                    "MetaTrader5 package is not installed"
                ) from exc
            self._mt5 = mt5

        mt5 = self._require_mt5()
        initialize = mt5.initialize
        connected = (
            initialize(self._terminal_path)
            if self._terminal_path
            else initialize()
        )
        if not connected:
            error = mt5.last_error()
            raise MT5ConnectionError(f"MT5 initialization failed: {error}")

    def _require_mt5(self) -> Any:
        """Return the loaded package after ensuring it exists."""
        if self._mt5 is None:
            raise MT5ConnectionError("MT5 is not connected")
        return self._mt5

    def shutdown(self) -> None:
        """Close the MT5 terminal connection if the package was loaded."""
        if self._mt5 is not None:
            self._mt5.shutdown()

    def get_ticks(self, symbol: str, start: datetime, end: datetime) -> Sequence[Any]:
        """Retrieve raw ticks after checking terminal availability."""
        self.ensure_connected()
        mt5 = self._require_mt5()
        ticks = mt5.copy_ticks_range(symbol, start, end, mt5.COPY_TICKS_ALL)
        if ticks is None:
            raise MT5ConnectionError(f"tick retrieval failed for {symbol}")
        return cast(Sequence[Any], ticks)

    def _broker_utc_offset_seconds(self, symbol: str | None = None) -> int:
        """Calculate the integer hour offset between broker terminal time and UTC."""
        import time

        try:
            mt5 = self._require_mt5()
            tick = mt5.symbol_info_tick(symbol or "XAUUSD")
            if tick is not None and getattr(tick, "time", 0) > 0:
                diff = tick.time - time.time()
                return int(round(diff / 3600.0) * 3600)
        except Exception:
            pass
        return 0

    def get_rates(
        self, symbol: str, timeframe: str, start: datetime, end: datetime
    ) -> Sequence[Any]:
        """Retrieve raw rates for a supported timeframe normalized to UTC."""
        if timeframe.upper() not in {"M15", "H1"}:
            raise ValueError(f"unsupported MT5 timeframe: {timeframe}")
        self.ensure_connected()
        mt5 = self._require_mt5()
        timeframe_constant = getattr(mt5, f"TIMEFRAME_{timeframe.upper()}", None)
        if timeframe_constant is None:
            raise ValueError(f"unsupported MT5 timeframe: {timeframe}")

        offset = self._broker_utc_offset_seconds(symbol)
        query_start = start + timedelta(seconds=offset) if offset else start
        query_end = end + timedelta(seconds=offset) if offset else end

        rates = mt5.copy_rates_range(symbol, timeframe_constant, query_start, query_end)
        if rates is None:
            raise MT5ConnectionError(
                f"candle retrieval failed for {symbol}/{timeframe}"
            )
        if offset and len(rates) > 0:
            try:
                rates = rates.copy()
                rates["time"] = rates["time"] - offset
            except Exception:
                pass
        return cast(Sequence[Any], rates)

    def get_tick(self, symbol: str) -> Tick:
        """Retrieve and normalize the current bid/ask tick to UTC."""
        self.ensure_connected()
        mt5 = self._require_mt5()
        raw_tick = mt5.symbol_info_tick(symbol)
        if raw_tick is None:
            raise MT5ConnectionError(f"current tick unavailable for {symbol}")
        offset = self._broker_utc_offset_seconds(symbol)
        return Tick(
            symbol=symbol,
            timestamp=datetime.fromtimestamp(raw_tick.time - offset, tz=UTC),
            bid=Decimal(str(raw_tick.bid)),
            ask=Decimal(str(raw_tick.ask)),
        )

    def get_symbol_specification(self, symbol: str) -> SymbolSpecification:
        """Retrieve broker symbol properties."""
        self.ensure_connected()
        mt5 = self._require_mt5()
        info = mt5.symbol_info(symbol)
        if info is None:
            raise MT5ConnectionError(f"symbol specification unavailable for {symbol}")
        tick_size = Decimal(str(info.trade_tick_size))
        tick_value = Decimal(str(info.trade_tick_value))
        contract_size = Decimal(str(info.trade_contract_size))
        if symbol.upper().startswith("XAU") and contract_size > 0 and tick_size > 0:
            std_tick_value = contract_size * tick_size
            if tick_value < std_tick_value:
                tick_value = std_tick_value

        return SymbolSpecification(
            symbol=symbol,
            point=Decimal(str(info.point)),
            tick_size=tick_size,
            tick_value=tick_value,
            contract_size=contract_size,
            volume_min=Decimal(str(info.volume_min)),
            volume_max=Decimal(str(info.volume_max)),
            volume_step=Decimal(str(info.volume_step)),
            currency_profit=str(info.currency_profit),
        )

    def get_account_snapshot(self) -> AccountSnapshot:
        """Retrieve account state from MT5."""
        self.ensure_connected()
        mt5 = self._require_mt5()
        info = mt5.account_info()
        if info is None:
            raise MT5ConnectionError("account information unavailable")
        return AccountSnapshot(
            currency=str(info.currency),
            balance=Decimal(str(info.balance)),
            equity=Decimal(str(info.equity)),
            margin_free=Decimal(str(info.margin_free)),
            captured_at=datetime.now(UTC),
        )
