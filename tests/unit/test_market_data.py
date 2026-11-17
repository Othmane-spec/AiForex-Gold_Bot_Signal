"""Market-data adapter and validation tests."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from app.market_data.candle_collector import CandleCollector
from app.market_data.data_validator import DataValidator
from app.market_data.errors import (
    DataValidationError,
    MarketDataGapError,
    MarketDataUnavailableError,
    SymbolMappingError,
)
from app.market_data.errors import MT5ConnectionError
from app.market_data.mt5_connector import MetaTrader5Connector
from app.market_data.symbol_mapper import SymbolMapper
from app.market_data.types import Candle, Tick


def _candle(open_time: datetime, *, complete: bool = True) -> Candle:
    return Candle(
        symbol="XAUUSD",
        timeframe="M15",
        open_time=open_time,
        open=Decimal("2000"),
        high=Decimal("2010"),
        low=Decimal("1990"),
        close=Decimal("2005"),
        tick_volume=10,
        spread=Decimal("0.3"),
        is_complete=complete,
    )


def test_symbol_mapper_requires_explicit_broker_mapping() -> None:
    mapper = SymbolMapper({"xauusd": "XAUUSDm"})

    assert mapper.resolve("XAUUSD") == "XAUUSDm"
    with pytest.raises(SymbolMappingError):
        mapper.resolve("EURUSD")


def test_validator_rejects_duplicate_and_incomplete_candles() -> None:
    timestamp = datetime(2026, 1, 1, tzinfo=UTC)
    validator = DataValidator()

    with pytest.raises(DataValidationError, match="duplicate"):
        validator.validate_candles([_candle(timestamp), _candle(timestamp)])
    with pytest.raises(DataValidationError, match="incomplete"):
        validator.validate_candles([_candle(timestamp, complete=False)])


def test_validator_rejects_stale_ticks() -> None:
    now = datetime.now(UTC)
    tick = Tick(
        "XAUUSDm",
        now - timedelta(seconds=31),
        Decimal("2000"),
        Decimal("2001"),
    )

    with pytest.raises(DataValidationError, match="stale"):
        DataValidator(max_tick_age_seconds=30).validate_tick(tick, now=now)


def test_normalize_converts_mt5_epoch_and_excludes_open_candle() -> None:
    now = datetime(2026, 1, 1, 12, 16, tzinfo=UTC)
    rows = [
        {
            "time": int(datetime(2026, 1, 1, 12, 0, tzinfo=UTC).timestamp()),
            "open": 2000,
            "high": 2010,
            "low": 1990,
            "close": 2005,
            "tick_volume": 10,
            "spread": 3,
        },
        {
            "time": int(datetime(2026, 1, 1, 12, 15, tzinfo=UTC).timestamp()),
            "open": 2005,
            "high": 2015,
            "low": 2000,
            "close": 2010,
            "tick_volume": 5,
            "spread": 3,
        },
    ]

    candles = CandleCollector.normalize(rows, "XAUUSD", "M15", now=now)

    assert candles[0].is_complete is True
    assert candles[1].is_complete is False
    with pytest.raises(DataValidationError, match="incomplete"):
        DataValidator().validate_candles(candles)


def test_freshness_monitor_rejects_empty_data() -> None:
    from app.market_data.collection_service import FreshnessMonitor

    with pytest.raises(MarketDataUnavailableError, match="no completed"):
        FreshnessMonitor(timedelta(minutes=15)).validate([], datetime.now(UTC))


def test_freshness_monitor_uses_candle_close_time() -> None:
    from app.market_data.collection_service import FreshnessMonitor

    candle = _candle(datetime(2026, 1, 1, 12, 0, tzinfo=UTC))
    FreshnessMonitor(timedelta(minutes=2)).validate(
        [candle], datetime(2026, 1, 1, 12, 16, tzinfo=UTC)
    )


def test_validator_rejects_missing_candle_interval() -> None:
    # 2026-01-01 was a Thursday at 12:00 UTC - abnormal intraday gap
    timestamp = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)

    with pytest.raises(MarketDataGapError, match="candle gap"):
        DataValidator().validate_gaps(
            [_candle(timestamp), _candle(timestamp + timedelta(minutes=30))]
        )


def test_validator_allows_weekend_closure_gap() -> None:
    # 2026-01-02 was Friday (close at 21:00), 2026-01-04 was Sunday (open at 22:00)
    friday_close = datetime(2026, 1, 2, 21, 0, tzinfo=UTC)
    sunday_open = datetime(2026, 1, 4, 22, 0, tzinfo=UTC)

    candles = [_candle(friday_close), _candle(sunday_open)]
    validated = DataValidator().validate_gaps(candles)
    assert len(validated) == 2


def test_validator_allows_daily_rollover_break() -> None:
    # 2026-01-05 was Monday, 1-hour maintenance break between 21:00 and 22:00
    mon_pre = datetime(2026, 1, 5, 21, 0, tzinfo=UTC)
    mon_post = datetime(2026, 1, 5, 22, 0, tzinfo=UTC)

    candles = [_candle(mon_pre), _candle(mon_post)]
    validated = DataValidator().validate_gaps(candles)
    assert len(validated) == 2


def test_mt5_connector_reuses_connection_and_selects_symbol() -> None:
    initialize = Mock(return_value=True)
    fake_mt5 = SimpleNamespace(
        initialize=initialize,
        shutdown=Mock(),
        symbol_select=Mock(return_value=True),
        symbol_info_tick=lambda symbol: SimpleNamespace(
            time=int(datetime(2026, 1, 5, 12, tzinfo=UTC).timestamp()),
            bid=2000.0,
            ask=2000.2,
        ),
        TIMEFRAME_M15=15,
        copy_rates_range=lambda *args: [],
        last_error=lambda: (1, "failed"),
    )
    connector = MetaTrader5Connector()

    with patch("app.market_data.mt5_connector.importlib.import_module", return_value=fake_mt5):
        connector.get_rates(
            "XAUUSDm",
            "M15",
            datetime(2026, 1, 5, 12, tzinfo=UTC),
            datetime(2026, 1, 5, 13, tzinfo=UTC),
        )
        connector.get_tick("XAUUSDm")

    assert connector._connected is True
    assert initialize.call_count == 1
    assert fake_mt5.symbol_select.call_count == 2


def test_mt5_connector_raises_when_symbol_selection_fails() -> None:
    fake_mt5 = SimpleNamespace(
        initialize=lambda: True,
        symbol_select=lambda symbol, enabled: False,
        last_error=lambda: (1, "failed"),
    )
    connector = MetaTrader5Connector()

    with patch("app.market_data.mt5_connector.importlib.import_module", return_value=fake_mt5):
        with pytest.raises(MT5ConnectionError, match="select MT5 symbol"):
            connector.get_rates(
                "XAUUSDm",
                "M15",
                datetime(2026, 1, 5, 12, tzinfo=UTC),
                datetime(2026, 1, 5, 13, tzinfo=UTC),
            )
