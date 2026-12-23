"""Supervised market-data worker tests."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pandas as pd
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.database.models.base import Base
from app.database.models.entities import MarketCandle
from app.database.repositories import SymbolRepository
from app.market_data.errors import MarketDataError
from app.market_data.repository import MarketDataRepository
from app.market_data.runner import MarketDataProcess, build_process


class FakeGateway:
    """Minimal MT5 gateway for worker integration tests."""

    def __init__(self) -> None:
        self.was_shutdown = False

    def get_rates(self, symbol: str, timeframe: str, start: datetime, end: datetime):
        del symbol, start, end
        assert timeframe == "M15"
        return [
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

    def shutdown(self) -> None:
        self.was_shutdown = True


def test_worker_collects_and_commits_each_symbol(tmp_path: Path) -> None:
    database_url = f"sqlite:///{tmp_path / 'worker.db'}"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    gateway = FakeGateway()
    process = MarketDataProcess(
        gateway,
        {"XAUUSD": "XAUUSDm"},
        database_url,
        lookback_candles=2,
    )

    collected = process.collect_timeframe(
        "M15", now=datetime(2026, 1, 1, 12, 31, tzinfo=UTC)
    )
    # A new process replaying the same window must not create extra rows.
    restarted = MarketDataProcess(
        gateway, {"XAUUSD": "XAUUSDm"}, database_url, lookback_candles=2
    )
    restarted.collect_timeframe("M15", now=datetime(2026, 1, 1, 12, 31, tzinfo=UTC))
    process.shutdown()

    with Session(engine) as session:
        assert collected == 2
        assert len(session.scalars(select(MarketCandle)).all()) == 2
    assert gateway.was_shutdown is True


@pytest.mark.parametrize("qualified", [True, False])
def test_worker_waits_for_late_hourly_candle(tmp_path, monkeypatch, qualified):
    database_url = f"sqlite:///{tmp_path / 'late-candle.db'}"
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        SymbolRepository(session).upsert_mapping("XAUUSD", "XAUUSDm", "metal")
        session.commit()

    gateway = Mock()
    gateway.get_tick.side_effect = MarketDataError("fixture stops after candle checks")
    process = MarketDataProcess(
        gateway, {"XAUUSD": "XAUUSDm"}, database_url, signal_worker=Mock()
    )
    boundary = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    process._analysis_boundary = boundary
    # A fully qualified synthetic history is needed to isolate late-candle behavior.
    monkeypatch.setattr(
        "app.market_data.runner.get_settings",
        lambda: Settings(
            _env_file=None,
            market_data_ema200_qualified_since_utc=(
                boundary - timedelta(days=60) if qualified else None
            ),
        ),
    )
    last_open = {
        "H1": boundary - timedelta(hours=2),
        "M15": boundary - timedelta(minutes=15),
    }

    def candles(self, symbol_id, timeframe, limit):
        return pd.DataFrame(
            {
                "open": [1] * limit,
                "high": [1] * limit,
                "low": [1] * limit,
                "close": [1] * limit,
                "tick_volume": [1] * limit,
                "is_complete": [True] * limit,
            },
            index=pd.date_range(
                end=last_open[timeframe],
                periods=limit,
                freq="h" if timeframe == "H1" else "15min",
            ),
        )

    def collect(timeframe, *, now):
        assert timeframe == "H1"
        last_open[timeframe] = boundary - timedelta(hours=1)
        return 1

    monkeypatch.setattr(MarketDataRepository, "get_candles_dataframe", candles)
    monkeypatch.setattr(process, "collect_timeframe", collect)
    process.evaluate_signals(now=boundary)
    gateway.get_tick.assert_not_called()
    process._retry_candle_collection(boundary + timedelta(seconds=20))
    process._retry_candle_collection(boundary + timedelta(seconds=40))
    if qualified:
        gateway.get_tick.assert_called_once_with("XAUUSDm")
    else:
        gateway.get_tick.assert_not_called()


def test_decision_retry_after_database_failure():
    process = MarketDataProcess(
        Mock(), {"XAUUSD": "XAUUSD"}, "sqlite://", signal_worker=Mock()
    )
    now = datetime(2026, 12, 21, 16, 30, tzinfo=UTC)
    process._analysis_boundary = now
    process.evaluate_signals = Mock(side_effect=ConnectionError("database unavailable"))
    process._evaluate_pending_boundary(now)
    assert process._pending_candles == {"XAUUSD": {"H1", "M15"}}
    process.collect_timeframe = Mock(return_value=200)
    process._retry_candle_collection(now + timedelta(minutes=15))
    process.collect_timeframe.assert_not_called()
    assert process._pending_candles == {}


def test_restart_outside_decision_sla_never_reads_database(monkeypatch):
    process = MarketDataProcess(
        Mock(), {"XAUUSD": "XAUUSD"}, "sqlite://", signal_worker=Mock()
    )
    database = Mock(side_effect=AssertionError("must not access database"))
    monkeypatch.setattr("app.market_data.runner.session_scope", database)
    assert (
        process.evaluate_signals(now=datetime(2026, 12, 21, 16, 38, tzinfo=UTC)) == []
    )
    database.assert_not_called()


def test_retry_does_not_evaluate_after_conflicting_broker_history():
    process = MarketDataProcess(
        Mock(), {"XAUUSD": "XAUUSD"}, "sqlite://", signal_worker=Mock()
    )
    now = datetime(2026, 12, 21, 16, 30, tzinfo=UTC)
    process._analysis_boundary = now
    process._pending_candles = {"XAUUSD": {"H1", "M15"}}
    process.collect_timeframe = Mock(side_effect=MarketDataError("stored mismatch"))
    process.evaluate_signals = Mock()
    process._retry_candle_collection(now + timedelta(seconds=20))
    process.evaluate_signals.assert_not_called()
    assert process._pending_candles


def test_production_worker_requires_ai_key_unless_explicitly_disabled():
    settings = Settings(
        _env_file=None,
        database_url="sqlite:///:memory:",
        nvidia_api_key=None,
    )
    with pytest.raises(ValueError, match="NVIDIA_API_KEY"):
        build_process(settings)
    settings.ai_deterministic_only = True
    assert isinstance(build_process(settings), MarketDataProcess)
