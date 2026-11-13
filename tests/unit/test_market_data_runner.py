"""Supervised market-data worker tests."""

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.database.models.base import Base
from app.database.models.entities import MarketCandle
from app.market_data.runner import MarketDataProcess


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
