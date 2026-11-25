"""M15/H1 market-data scheduling without order execution."""

import logging
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from threading import Event
from time import sleep

from app.market_data.errors import MarketDataError
from app.monitoring.alerts import AlertService

logger = logging.getLogger(__name__)


class MarketDataScheduler:
    """Run collection callbacks at UTC M15 and H1 candle boundaries."""

    def __init__(
        self,
        jobs: Mapping[str, Callable[[], None]],
        *,
        alerts: AlertService | None = None,
        poll_seconds: float = 1.0,
        sleeper: Callable[[float], None] = sleep,
        on_tick: Callable[[datetime], None] | None = None,
    ) -> None:
        if set(jobs) - {"M15", "H1"}:
            raise ValueError("only M15 and H1 scheduler jobs are supported")
        if poll_seconds <= 0:
            raise ValueError("poll_seconds must be positive")
        self._jobs = dict(jobs)
        self._alerts = alerts
        self._poll_seconds = poll_seconds
        self._sleeper = sleeper
        self._on_tick = on_tick
        # Track last executed boundary per timeframe to avoid double-fire
        # and eliminate the fragile "now.second < 2" window.
        self._last_executed: dict[str, datetime] = {}

    @staticmethod
    def _boundary_for(now: datetime, timeframe: str) -> datetime:
        """Return the most recent candle-close boundary at or before *now*."""
        truncated = now.replace(second=0, microsecond=0)
        if timeframe == "H1":
            return truncated.replace(minute=0)
        # M15 — round down to the nearest 15-minute mark
        return truncated.replace(minute=(truncated.minute // 15) * 15)

    def due_timeframes(self, now: datetime) -> tuple[str, ...]:
        """Return jobs whose candle boundary has been reached but not yet executed.

        Unlike the previous implementation which relied on ``now.second < 2``
        (a fragile 2-second window), this version compares the current
        boundary against the last executed boundary.  It fires once per
        boundary regardless of poll rate, system load, or clock jitter.
        """
        if now.tzinfo is None or now.utcoffset() != UTC.utcoffset(None):
            raise ValueError("now must be timezone-aware UTC")
        due: list[str] = []
        for timeframe in ("M15", "H1"):
            if timeframe not in self._jobs:
                continue
            boundary = self._boundary_for(now, timeframe)
            if self._last_executed.get(timeframe) != boundary:
                due.append(timeframe)
        return tuple(due)

    def run_due(self, now: datetime) -> tuple[str, ...]:
        """Run each due job once and alert on known market-data failures."""
        completed: list[str] = []
        for timeframe in self.due_timeframes(now):
            boundary = self._boundary_for(now, timeframe)
            try:
                self._jobs[timeframe]()
            except MarketDataError as exc:
                if self._alerts is not None:
                    self._alerts.job_failure(f"mt5_{timeframe.lower()}", str(exc))
                logger.exception("scheduled market-data job failed: %s", timeframe)
                self._last_executed[timeframe] = boundary
                continue
            except Exception as exc:
                if self._alerts is not None:
                    self._alerts.job_failure(f"job_{timeframe.lower()}", str(exc))
                logger.exception(
                    "unexpected failure in scheduled job: %s: %s", timeframe, exc
                )
                self._last_executed[timeframe] = boundary
                continue
            self._last_executed[timeframe] = boundary
            completed.append(timeframe)
        return tuple(completed)

    def run_forever(self, stop_event: Event) -> None:
        """Poll until stopped; callbacks remain responsible for persistence."""
        while not stop_event.is_set():
            try:
                now = datetime.now(UTC).replace(microsecond=0)
                if self.due_timeframes(now):
                    self.run_due(now)
                if self._on_tick is not None:
                    self._on_tick(now)
            except Exception as exc:
                logger.exception("unexpected error in scheduler polling loop: %s", exc)
            self._sleeper(self._poll_seconds)
