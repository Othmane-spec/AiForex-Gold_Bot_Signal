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
    process.shutdown()

    with Session(engine) as session:
        assert collected == 2
        assert len(session.scalars(select(MarketCandle)).all()) == 2
    assert gateway.was_shutdown is True


def test_worker_waits_for_late_hourly_candle(tmp_path, monkeypatch):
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
    last_open = {
        "H1": boundary - timedelta(hours=2),
        "M15": boundary - timedelta(minutes=15),
    }

    def candles(self, symbol_id, timeframe, limit):
        return pd.DataFrame(
            {"close": [1] * 200},
            index=pd.date_range(
                end=last_open[timeframe],
                periods=200,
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
    gateway.get_tick.assert_called_once_with("XAUUSDm")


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
