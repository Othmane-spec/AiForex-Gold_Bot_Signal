"""MT5 adapter boundary with lazy vendor-package loading."""

import importlib
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Protocol, cast

from app.market_data.errors import MT5ConnectionError
from app.market_data.types import AccountSnapshot, SymbolSpecification, Tick
from app.performance.broker_history import (
    BrokerDeal,
    DealClock,
    PositionEvidence,
    UnmatchedPosition,
    account_key,
)
from app.risk.state_tracker import AccountDayReference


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

    def get_flat_demo_day_reference(
        self, expected_account: str
    ) -> AccountDayReference | None:
        """Qualify a demo with only its initial deposit; otherwise no reference."""

    def estimate_position_risk(
        self,
        symbol: str,
        expected_account: str,
        direction: str,
        volume: Decimal,
        entry: Decimal,
        stop: Decimal,
    ) -> tuple[Decimal, Decimal]:
        """Read-only broker loss and margin estimate in account currency."""

    def get_closed_trades(
        self, start: datetime, end: datetime
    ) -> Sequence["BrokerClosedTrade"]:
        """Retrieve grouped broker positions that closed in the interval."""

    def get_position_evidence(self, account: str, position_id: str) -> PositionEvidence:
        """Retrieve all position deals and its current residual under one account."""


@dataclass(frozen=True, slots=True)
class BrokerClosedTrade:
    """Normalized MT5 position close, including realized broker PnL."""

    position_id: str
    ticket: str
    symbol: str
    direction: str
    entry_price: Decimal
    exit_price: Decimal
    volume: Decimal
    pnl: Decimal
    closed_at: datetime


class MetaTrader5Connector:
    """Concrete adapter around the MetaTrader5 Python package."""

    def __init__(
        self,
        terminal_path: str | None = None,
        *,
        broker_utc_offset_hours: int | None = None,
        require_known_offset: bool = False,
        deal_clock: DealClock | None = None,
    ) -> None:
        if broker_utc_offset_hours is not None and not (
            -12 <= broker_utc_offset_hours <= 14
        ):
            raise ValueError("broker_utc_offset_hours must be between -12 and 14")
        self._terminal_path = terminal_path
        self._configured_utc_offset_seconds = (
            broker_utc_offset_hours * 3600
            if broker_utc_offset_hours is not None
            else None
        )
        self._cached_utc_offset_seconds: int | None = None
        self._require_known_offset = require_known_offset
        self._mt5: Any | None = None
        self._connected = False
        self._deal_clock = deal_clock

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
        if self._connected:
            terminal_info_fn = getattr(mt5, "terminal_info", None)
            if terminal_info_fn is not None:
                term = terminal_info_fn()
                if term is None or not getattr(term, "connected", True):
                    self._connected = False
            if self._connected:
                return

        initialize = mt5.initialize
        connected = (
            initialize(self._terminal_path) if self._terminal_path else initialize()
        )
        if not connected:
            self._connected = False
            error = mt5.last_error()
            raise MT5ConnectionError(f"MT5 initialization failed: {error}")
        self._connected = True

    def _ensure_symbol_selected(self, symbol: str) -> None:
        """Make the broker symbol available to the terminal before querying it."""
        mt5 = self._require_mt5()
        info_fn = getattr(mt5, "symbol_info", None)
        if info_fn is not None:
            info = info_fn(symbol)
            if info is not None and (
                getattr(info, "visible", False) or getattr(info, "select", False)
            ):
                return
        if not mt5.symbol_select(symbol, True):
            if info_fn is not None:
                info = info_fn(symbol)
                if info is not None and (
                    getattr(info, "visible", False) or getattr(info, "select", False)
                ):
                    return
            self._connected = False
            raise MT5ConnectionError(f"failed to select MT5 symbol {symbol}")

    def _require_mt5(self) -> Any:
        """Return the loaded package after ensuring it exists."""
        if self._mt5 is None:
            raise MT5ConnectionError("MT5 is not connected")
        return self._mt5

    def shutdown(self) -> None:
        """Close the MT5 terminal connection if the package was loaded."""
        if self._mt5 is not None:
            self._mt5.shutdown()
        self._connected = False

    def get_ticks(self, symbol: str, start: datetime, end: datetime) -> Sequence[Any]:
        """Retrieve raw ticks after checking terminal availability."""
        self.ensure_connected()
        mt5 = self._require_mt5()
        self._ensure_symbol_selected(symbol)
        ticks = mt5.copy_ticks_range(symbol, start, end, mt5.COPY_TICKS_ALL)
        if ticks is None:
            raise MT5ConnectionError(f"tick retrieval failed for {symbol}")
        return cast(Sequence[Any], ticks)

    @staticmethod
    def _is_weekend_closure_now(now_ts: float) -> bool:
        """Return True during standard Forex/Metals weekend closure (UTC)."""
        now_dt = datetime.fromtimestamp(now_ts, tz=UTC)
        wd = now_dt.weekday()
        if wd == 5:  # Saturday
            return True
        if wd == 6 and now_dt.hour < 21:  # Sunday before open
            return True
        if wd == 4 and now_dt.hour >= 22:  # Friday after close
            return True
        return False

    def _broker_utc_offset_seconds(self, symbol: str | None = None) -> int:
        """Return broker server UTC offset without drifting on stale weekend ticks."""
        if self._configured_utc_offset_seconds is not None:
            return self._configured_utc_offset_seconds

        import time

        now_ts = time.time()
        try:
            mt5 = self._require_mt5()
            tick = mt5.symbol_info_tick(symbol or "XAUUSD")
            tick_time = getattr(tick, "time", 0) if tick is not None else 0
            if tick_time > 0:
                diff = tick_time - now_ts
                candidate = int(round(diff / 3600.0) * 3600)
                within_tz_bounds = -12 * 3600 <= candidate <= 14 * 3600
                aligned_to_hour = abs(diff - candidate) <= 180.0
                if (
                    within_tz_bounds
                    and aligned_to_hour
                    and not self._is_weekend_closure_now(now_ts)
                ):
                    self._cached_utc_offset_seconds = candidate
                    return candidate
        except Exception:
            pass
        if self._cached_utc_offset_seconds is not None:
            return self._cached_utc_offset_seconds
        return 0

    def _market_data_offset(self, symbol: str) -> int:
        previous = self._cached_utc_offset_seconds
        if (
            self._require_known_offset
            and self._configured_utc_offset_seconds is None
            and previous is None
        ):
            # A frozen tick can look like a valid offset an hour away. Require
            # observable progression before the first live inference.
            from time import sleep

            mt5 = self._require_mt5()
            first = mt5.symbol_info_tick(symbol)
            first_ms = getattr(first, "time_msc", None)
            if first_ms is None:
                raise MT5ConnectionError(f"unverified broker UTC offset for {symbol}")
            for _ in range(6):
                sleep(0.5)
                later = mt5.symbol_info_tick(symbol)
                if getattr(later, "time_msc", 0) > first_ms:
                    break
            else:
                raise MT5ConnectionError(f"unverified broker UTC offset for {symbol}")
        offset = self._broker_utc_offset_seconds(symbol)
        if self._require_known_offset and previous is not None and previous != offset:
            self._cached_utc_offset_seconds = previous
            raise MT5ConnectionError(
                f"broker UTC offset changed for {symbol}; session verification required"
            )
        if (
            self._require_known_offset
            and self._configured_utc_offset_seconds is None
            and self._cached_utc_offset_seconds is None
        ):
            raise MT5ConnectionError(f"unverified broker UTC offset for {symbol}")
        return offset

    def get_rates(
        self, symbol: str, timeframe: str, start: datetime, end: datetime
    ) -> Sequence[Any]:
        """Retrieve raw rates for a supported timeframe normalized to UTC."""
        if timeframe.upper() not in {"M15", "H1"}:
            raise ValueError(f"unsupported MT5 timeframe: {timeframe}")
        self.ensure_connected()
        mt5 = self._require_mt5()
        self._ensure_symbol_selected(symbol)
        timeframe_constant = getattr(mt5, f"TIMEFRAME_{timeframe.upper()}", None)
        if timeframe_constant is None:
            raise ValueError(f"unsupported MT5 timeframe: {timeframe}")

        offset = self._market_data_offset(symbol)
        query_start = start + timedelta(seconds=offset) if offset else start
        query_end = end + timedelta(seconds=offset) if offset else end

        rates = mt5.copy_rates_range(symbol, timeframe_constant, query_start, query_end)
        if rates is None:
            self._connected = False
            raise MT5ConnectionError(
                f"candle retrieval failed for {symbol}/{timeframe}"
            )
        if offset and len(rates) > 0:
            try:
                rates = rates.copy()
                rates["time"] = rates["time"] - offset
            except Exception as exc:
                raise MT5ConnectionError(
                    f"could not normalize broker timestamps for {symbol}/{timeframe}"
                ) from exc
        return cast(Sequence[Any], rates)

    def get_tick(self, symbol: str) -> Tick:
        """Retrieve and normalize the current bid/ask tick to UTC."""
        self.ensure_connected()
        mt5 = self._require_mt5()
        self._ensure_symbol_selected(symbol)
        raw_tick = mt5.symbol_info_tick(symbol)
        if raw_tick is None:
            raise MT5ConnectionError(f"current tick unavailable for {symbol}")
        offset = self._market_data_offset(symbol)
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
        self._ensure_symbol_selected(symbol)
        info = mt5.symbol_info(symbol)
        if info is None:
            raise MT5ConnectionError(f"symbol specification unavailable for {symbol}")
        tick_size = Decimal(str(info.trade_tick_size))
        tick_value = Decimal(str(info.trade_tick_value))
        contract_size = Decimal(str(info.trade_contract_size))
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
            tick_value_profit=Decimal(str(info.trade_tick_value_profit))
            if hasattr(info, "trade_tick_value_profit")
            else None,
            tick_value_loss=Decimal(str(info.trade_tick_value_loss))
            if hasattr(info, "trade_tick_value_loss")
            else None,
            stops_level_points=int(info.trade_stops_level)
            if hasattr(info, "trade_stops_level")
            else None,
            volume_limit=Decimal(str(info.volume_limit))
            if hasattr(info, "volume_limit")
            else None,
            captured_at=datetime.now(UTC),
        )

    def get_account_snapshot(self) -> AccountSnapshot:
        """Retrieve account state from MT5."""
        self.ensure_connected()
        mt5 = self._require_mt5()
        info = mt5.account_info()
        if info is None:
            raise MT5ConnectionError("account information unavailable")
        open_positions = mt5.positions_total()
        if open_positions is None or open_positions < 0:
            raise MT5ConnectionError("open position count unavailable")
        pending = mt5.orders_total() if hasattr(mt5, "orders_total") else None
        key = (
            account_key(str(info.server), str(info.login))
            if hasattr(info, "server") and hasattr(info, "login")
            else None
        )
        return AccountSnapshot(
            currency=str(info.currency),
            balance=Decimal(str(info.balance)),
            equity=Decimal(str(info.equity)),
            margin_free=Decimal(str(info.margin_free)),
            captured_at=datetime.now(UTC),
            open_positions=int(open_positions),
            account_key=key,
            pending_orders=int(pending)
            if pending is not None and pending >= 0
            else None,
            currency_digits=int(getattr(info, "currency_digits", 2)),
        )

    def estimate_position_risk(
        self,
        symbol: str,
        expected_account: str,
        direction: str,
        volume: Decimal,
        entry: Decimal,
        stop: Decimal,
    ) -> tuple[Decimal, Decimal]:
        """Only calculation methods; never send or check an actual order."""
        self.ensure_connected()
        mt5 = self._require_mt5()
        info = mt5.account_info()
        if (
            info is None
            or account_key(str(info.server), str(info.login)) != expected_account
        ):
            raise MT5ConnectionError("account changed before risk calculation")
        action = mt5.ORDER_TYPE_BUY if direction == "BUY" else mt5.ORDER_TYPE_SELL
        pnl = mt5.order_calc_profit(
            action, symbol, float(volume), float(entry), float(stop)
        )
        margin = mt5.order_calc_margin(action, symbol, float(volume), float(entry))
        after = mt5.account_info()
        if (
            pnl is None
            or margin is None
            or after is None
            or account_key(str(after.server), str(after.login)) != expected_account
        ):
            raise MT5ConnectionError("broker estimate unavailable or account changed")
        loss = -Decimal(str(pnl))
        return loss, Decimal(str(margin))

    def get_flat_demo_day_reference(
        self, expected_account: str
    ) -> AccountDayReference | None:
        """A narrow, read-only bootstrap: one old funding deal and zero trade exposure.

        Reconcile the full returned balance history to the current flat account.
        The date guard is intentionally wider than all configured broker offsets;
        it does NOT qualify exact deal timestamps or a general traded account.
        """
        self.ensure_connected()
        mt5 = self._require_mt5()
        info = mt5.account_info()
        if (
            info is None
            or getattr(info, "trade_mode", None) != mt5.ACCOUNT_TRADE_MODE_DEMO
        ):
            return None
        before = self.get_account_snapshot()
        if (
            before.account_key != expected_account
            or before.open_positions != 0
            or before.pending_orders != 0
            or before.balance != before.equity
            or Decimal(str(getattr(info, "credit", "NaN"))) != 0
        ):
            return None
        now = datetime.now(UTC)
        day = now.replace(hour=0, minute=0, second=0, microsecond=0)
        start = datetime(1970, 1, 1, tzinfo=UTC)
        end = now + timedelta(days=1)
        deals = mt5.history_deals_get(start, end)
        count = mt5.history_deals_total(start, end)
        if deals is None or count != 1 or len(deals) != 1:
            return None
        deal = deals[0]
        if deal.type != mt5.DEAL_TYPE_BALANCE or int(deal.position_id) != 0:
            return None
        raw = datetime.fromtimestamp(int(deal.time), UTC)
        if raw >= day - timedelta(days=1):
            return None
        amount = Decimal(str(deal.profit))
        if not amount.is_finite() or amount <= 0 or amount != before.balance:
            return None
        if any(
            Decimal(str(getattr(deal, name, "NaN"))) != 0
            for name in ("commission", "swap", "fee")
        ):
            return None
        after = self.get_account_snapshot()
        if (
            after.account_key != expected_account
            or after.currency != before.currency
            or after.open_positions != 0
            or after.pending_orders != 0
            or after.balance != amount
            or after.equity != amount
            or mt5.history_deals_total(start, end) != 1
        ):
            return None
        return AccountDayReference(
            expected_account,
            before.currency,
            day,
            amount,
            Decimal("0"),
            after.captured_at,
            f"MT5_DEMO_FLAT_SINGLE_FUNDING_DEAL:{deal.ticket}; "
            "date guard >24h; zero open/pending; balance reconciled",
            0,
        )

    def get_closed_trades(
        self, start: datetime, end: datetime
    ) -> Sequence[BrokerClosedTrade]:
        """Legacy interval API cannot establish complete positions."""
        raise MT5ConnectionError(
            "interval-only reconciliation disabled; use position evidence"
        )

    def get_position_evidence(self, account: str, position_id: str) -> PositionEvidence:
        """Read full position history and bracket it with stable live snapshots.

        The deal clock must be separately qualified; candle offsets do not prove
        deal timestamps. Never use this adapter to open or close positions.
        """
        clock = self._deal_clock
        if clock is None or clock.account_key != account:
            raise UnmatchedPosition("account deal clock has not been qualified")
        if not position_id.isdigit() or int(position_id) <= 0:
            raise UnmatchedPosition("invalid position identifier")
        self.ensure_connected()
        mt5 = self._require_mt5()

        def identity() -> tuple[str, str, bool]:
            info = mt5.account_info()
            if info is None:
                raise MT5ConnectionError("MT5 account information unavailable")
            key = account_key(str(info.server), str(info.login))
            currency = str(info.currency)
            if key != account or not currency:
                raise UnmatchedPosition("connected account differs from claim")
            demo = info.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO
            return key, currency, demo

        def live() -> tuple[Decimal, str | None, str | None]:
            rows = mt5.positions_get()
            if rows is None:
                raise MT5ConnectionError("MT5 positions retrieval failed")
            # POSITION_IDENTIFIER differs from POSITION_TICKET, especially
            # under netting/service reopenings; never substitute ticket.
            if any(not hasattr(p, "identifier") for p in rows):
                raise UnmatchedPosition("live position identifiers unavailable")
            matches = [p for p in rows if str(p.identifier) == position_id]
            if len(matches) > 1:
                raise UnmatchedPosition("multiple live positions with same identifier")
            if not matches:
                return Decimal("0"), None, None
            row = matches[0]
            if row.type not in (mt5.POSITION_TYPE_BUY, mt5.POSITION_TYPE_SELL):
                raise UnmatchedPosition("invalid live position direction")
            side = "BUY" if row.type == mt5.POSITION_TYPE_BUY else "SELL"
            return Decimal(str(row.volume)), side, str(row.symbol)

        first_identity = identity()
        before = live()
        raw = mt5.history_deals_get(position=int(position_id))
        if raw is None:
            raise MT5ConnectionError("MT5 position history retrieval failed")
        after = live()
        if identity() != first_identity or before != after:
            raise UnmatchedPosition("account or live balance changed during read")
        entry_types = {
            mt5.DEAL_ENTRY_IN: "IN",
            mt5.DEAL_ENTRY_OUT: "OUT",
            mt5.DEAL_ENTRY_INOUT: "INOUT",
            mt5.DEAL_ENTRY_OUT_BY: "OUT_BY",
        }
        deals = []
        for d in raw:
            ms = int(d.time_msc)
            if ms <= 0 or int(d.time) != ms // 1000:
                raise UnmatchedPosition("inconsistent raw deal times")
            if d.type == mt5.DEAL_TYPE_BUY:
                direction = "BUY"
            elif d.type == mt5.DEAL_TYPE_SELL:
                direction = "SELL"
            else:
                direction = "OTHER"
            deals.append(
                BrokerDeal(
                    ticket=str(d.ticket),
                    order=str(d.order),
                    position_id=str(d.position_id),
                    symbol=str(d.symbol),
                    direction=direction,
                    entry=entry_types.get(d.entry, "OTHER"),
                    occurred_at=clock.normalize(ms),
                    raw_time_msc=ms,
                    volume=Decimal(str(d.volume)),
                    price=Decimal(str(d.price)),
                    profit=Decimal(str(d.profit)),
                    commission=Decimal(str(d.commission)),
                    swap=Decimal(str(d.swap)),
                    fee=Decimal(str(d.fee)),
                )
            )
        return PositionEvidence(
            first_identity[0],
            first_identity[1],
            first_identity[2],
            position_id,
            tuple(deals),
            after[0],
            after[1],
            after[2],
            datetime.now(UTC),
            clock.proof,
        )
