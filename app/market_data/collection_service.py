"""Operational orchestration for validated MT5 market-data collection."""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock
from time import sleep
from uuid import UUID

from app.market_data.candle_collector import CandleCollector, timeframe_interval
from app.market_data.data_validator import DataValidator
from app.market_data.errors import (
    CollectionInProgressError,
    MarketDataError,
    MarketDataUnavailableError,
    MT5ConnectionError,
)
from app.market_data.repository import MarketDataRepository
from app.market_data.types import Candle
from app.monitoring.alerts import AlertService
from app.monitoring.metrics import TradingMetrics

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class CollectionResult:
    """Outcome of one successful collection run."""

    symbol: str
    timeframe: str
    candles: tuple[Candle, ...]
    attempts: int
    collected_at: datetime


class FreshnessMonitor:
    """Fail closed when the newest completed candle is too old."""

    def __init__(self, maximum_age: timedelta) -> None:
        if maximum_age <= timedelta(0):
            raise ValueError("maximum_age must be positive")
        self._maximum_age = maximum_age

    def validate(self, candles: list[Candle], now: datetime) -> None:
        if not candles:
            raise MarketDataUnavailableError("no completed candles available")
        if now.tzinfo is None or now.utcoffset() != UTC.utcoffset(None):
            raise ValueError("now must be timezone-aware UTC")
        newest = max(
            candles,
            key=lambda candle: candle.open_time + timeframe_interval(candle.timeframe),
        )
        newest_close = newest.open_time + timeframe_interval(newest.timeframe)
        age = now - newest_close
        if age < timedelta(0) or age > self._maximum_age:
            raise MarketDataUnavailableError(
                f"market data is stale or future: newest candle age={age}"
            )


class MarketDataCollectionService:
    """Collect, validate, persist, and monitor completed MT5 candles."""

    def __init__(
        self,
        collector: CandleCollector,
        validator: DataValidator,
        repository: MarketDataRepository,
        *,
        retries: int = 2,
        retry_delay_seconds: float = 0.5,
        freshness: FreshnessMonitor | None = None,
        sleeper: Callable[[float], None] = sleep,
        alerts: AlertService | None = None,
        metrics: TradingMetrics | None = None,
    ) -> None:
        if retries < 0:
            raise ValueError("retries must not be negative")
        if retry_delay_seconds < 0:
            raise ValueError("retry_delay_seconds must not be negative")
        self._collector = collector
        self._validator = validator
        self._repository = repository
        self._retries = retries
        self._retry_delay_seconds = retry_delay_seconds
        self._freshness = freshness
        self._sleeper = sleeper
        self._alerts = alerts
        self._metrics = metrics
        self._locks: dict[tuple[str, str], Lock] = {}
        self._locks_guard = Lock()

    def collect(
        self,
        canonical_symbol: str,
        timeframe: str,
        start: datetime,
        end: datetime,
        symbol_id: UUID,
        *,
        now: datetime | None = None,
    ) -> CollectionResult:
        """Run one locked collection with bounded retries."""
        key = (canonical_symbol.upper(), timeframe.upper())
        lock = self._lock_for(key)
        if not lock.acquire(blocking=False):
            raise CollectionInProgressError(f"collection already running for {key}")

        current = now or datetime.now(UTC)
        try:
            for attempt in range(1, self._retries + 2):
                try:
                    rows = self._collector.collect(
                        canonical_symbol, timeframe, start, end
                    )
                    candles = self._validator.validate_candles(
                        (
                            candle
                            for candle in self._collector.normalize(
                                rows, canonical_symbol, timeframe, now=current
                            )
                            if candle.is_complete
                        ),
                        now=current,
                    )
                    candles = self._validator.validate_gaps(candles)
                    if self._freshness is not None:
                        self._freshness.validate(candles, current)
                    if self._metrics is not None and candles:
                        newest = max(
                            candle.open_time + timeframe_interval(candle.timeframe)
                            for candle in candles
                        )
                        self._metrics.data_age_seconds.labels(
                            canonical_symbol, timeframe.upper()
                        ).set((current - newest).total_seconds())
                    self._repository.store_candles(
                        candles, symbol_id, verify_snapshot=True
                    )
                    return CollectionResult(
                        symbol=canonical_symbol,
                        timeframe=timeframe.upper(),
                        candles=tuple(candles),
                        attempts=attempt,
                        collected_at=current,
                    )
                except MT5ConnectionError:
                    if self._alerts is not None:
                        self._alerts.mt5_disconnected(
                            f"MT5 unavailable for {canonical_symbol}/{timeframe}"
                        )
                    if attempt > self._retries:
                        logger.exception(
                            "MT5 collection failed after %s attempts for %s/%s",
                            attempt,
                            canonical_symbol,
                            timeframe,
                        )
                        raise
                    logger.warning(
                        "MT5 collection attempt %s/%s failed for %s/%s",
                        attempt,
                        self._retries + 1,
                        canonical_symbol,
                        timeframe,
                    )
                    self._sleeper(self._retry_delay_seconds)
                except MarketDataUnavailableError:
                    if self._alerts is not None:
                        self._alerts.data_stale(
                            "stale or unavailable data for "
                            f"{canonical_symbol}/{timeframe}"
                        )
                    raise
                except MarketDataError as exc:
                    if self._alerts is not None:
                        self._alerts.job_failure(
                            f"mt5_{timeframe.lower()}",
                            str(exc),
                        )
                    raise
        finally:
            lock.release()

        raise AssertionError("collection loop exited without a result")

    def _lock_for(self, key: tuple[str, str]) -> Lock:
        with self._locks_guard:
            return self._locks.setdefault(key, Lock())
