"""Phase 1 regression tests: fail closed on unsuitable market observations."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest

from app.market_data.candle_collector import CandleCollector
from app.market_data.collection_service import FreshnessMonitor
from app.market_data.data_validator import DataValidator
from app.market_data.decision_quality import validate_decision_frames
from app.market_data.errors import DataValidationError, MarketDataError
from app.market_data.mt5_connector import MetaTrader5Connector
from app.market_data.types import Candle, Tick

NOW = datetime(2026, 12, 21, 16, 30, tzinfo=UTC)


def candle(time=NOW - timedelta(minutes=15)):
    return Candle(
        "XAUUSD",
        "M15",
        time,
        Decimal(10),
        Decimal(11),
        Decimal(9),
        Decimal(10),
        4,
        Decimal(1),
        True,
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"open": Decimal("NaN")},
        {"high": Decimal("Infinity")},
        {"low": Decimal(0)},
        {"spread": Decimal(-1)},
        {"spread": Decimal("NaN")},
        {"tick_volume": -1},
        {"open_time": NOW},
        {"open_time": NOW - timedelta(minutes=16)},
    ],
)
def test_invalid_candle_rejected(changes):
    with pytest.raises(DataValidationError):
        DataValidator().validate_candles([replace(candle(), **changes)], now=NOW)


def test_future_explicitly_complete_candle_is_not_complete():
    row = dict(
        time=NOW.timestamp(),
        open=10,
        high=11,
        low=9,
        close=10,
        tick_volume=4,
        is_complete=True,
    )
    assert not CandleCollector.normalize([row], "XAUUSD", "M15", now=NOW)[0].is_complete


@pytest.mark.parametrize(
    "bid,ask,age",
    [
        ("NaN", "11", 1),
        ("10", "Infinity", 1),
        ("12", "11", 1),
        ("10", "11", 121),
        ("10", "11", -1),
    ],
)
def test_invalid_or_stale_tick_rejected(bid, ask, age):
    tick = Tick("XAUUSD", NOW - timedelta(seconds=age), Decimal(bid), Decimal(ask))
    with pytest.raises(DataValidationError):
        DataValidator(120).validate_tick(tick, now=NOW)


def test_stale_weekend_data_not_accepted_for_decision():
    with pytest.raises(MarketDataError):
        FreshnessMonitor(timedelta(minutes=20)).validate(
            [candle(datetime(2026, 12, 18, 21, 0, tzinfo=UTC))],
            datetime(2026, 12, 20, 22, 0, tzinfo=UTC),
        )


def test_gap_order_and_false_rollover_rejected():
    past = candle(NOW - timedelta(minutes=30))
    with pytest.raises(DataValidationError, match="chronological"):
        DataValidator().validate_gaps([candle(), past])
    pre = candle(datetime(2026, 12, 21, 20, 0, tzinfo=UTC))
    with pytest.raises(DataValidationError, match="gap"):
        DataValidator().validate_gaps(
            [pre, replace(pre, open_time=pre.open_time + timedelta(hours=4))]
        )


@pytest.mark.parametrize("timeframe,minute", [("H1", 0), ("M15", 45)])
def test_observed_demo_winter_rollover(timeframe, minute):
    pre = replace(
        candle(datetime(2026, 12, 7, 20, minute, tzinfo=UTC)),
        timeframe=timeframe,
    )
    reopen = replace(pre, open_time=datetime(2026, 12, 7, 23, 0, tzinfo=UTC))
    assert DataValidator().validate_gaps([pre, reopen]) == [pre, reopen]
    with pytest.raises(DataValidationError, match="gap"):
        DataValidator().validate_gaps(
            [pre, replace(reopen, open_time=reopen.open_time + timedelta(hours=1))]
        )


def frames():
    data = {
        "open": 10.0,
        "high": 11.0,
        "low": 9.0,
        "close": 10.0,
        "tick_volume": 4,
        "is_complete": True,
    }
    h1 = pd.DataFrame(
        data,
        index=pd.date_range(
            end=NOW.replace(minute=0) - timedelta(hours=1), freq="h", periods=250
        ),
    )
    m15 = pd.DataFrame(
        data,
        index=pd.date_range(end=NOW - timedelta(minutes=15), freq="15min", periods=250),
    )
    return h1, m15


def test_decision_frames_valid_and_mismatch_blocks():
    h1, m15 = frames()
    validate_decision_frames("XAUUSD", h1, m15, NOW)
    h1.loc[h1.index[-1], "high"] = 12.0
    with pytest.raises(DataValidationError, match="mismatch"):
        validate_decision_frames("XAUUSD", h1, m15, NOW)


@pytest.mark.parametrize("defect", ["missing", "duplicate", "future", "short", "stale"])
def test_decision_frames_fail_closed(defect):
    h1, m15 = frames()
    if defect == "missing":
        m15 = m15.drop(m15.index[50])
    elif defect == "duplicate":
        m15 = pd.concat([m15.iloc[:51], m15.iloc[50:]])
    elif defect == "future":
        m15.index += timedelta(minutes=15)
    elif defect == "short":
        h1 = h1.tail(199)
    else:
        h1 = h1.iloc[:-1]
    with pytest.raises(DataValidationError):
        validate_decision_frames("XAUUSD", h1, m15, NOW)


def test_offset_unknown_blocks_strict_adapter():
    connector = MetaTrader5Connector(require_known_offset=True)
    connector._mt5 = SimpleNamespace(symbol_info_tick=Mock(return_value=None))
    with pytest.raises(MarketDataError, match="unverified broker UTC offset"):
        connector._market_data_offset("XAUUSD")


def test_strict_adapter_rejects_unverified_offset_change(monkeypatch):
    connector = MetaTrader5Connector(require_known_offset=True)
    connector._cached_utc_offset_seconds = 7200
    monkeypatch.setattr(connector, "_broker_utc_offset_seconds", lambda _: 3600)
    with pytest.raises(MarketDataError, match="offset changed"):
        connector._market_data_offset("XAUUSD")
    assert connector._cached_utc_offset_seconds == 7200


def test_offset_normalization_error_not_silently_ignored():
    connector = MetaTrader5Connector(broker_utc_offset_hours=2)
    connector._connected = True
    connector._mt5 = SimpleNamespace(
        symbol_select=lambda *_: True,
        TIMEFRAME_M15=15,
        copy_rates_range=lambda *_: [{"time": 123}],
    )
    with pytest.raises(MarketDataError, match="normalize broker timestamps"):
        connector.get_rates("XAUUSD", "M15", NOW - timedelta(hours=1), NOW)
