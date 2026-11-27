"""Timezone-aware XAUUSD session identification and range analysis."""

from datetime import UTC, date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

import pandas as pd

from app.sessions.types import (
    SessionContext,
    SessionKind,
    SessionMetrics,
    SessionSweepEvent,
    SessionWindow,
)


class TradingSessionEngine:
    """Build session context from UTC-normalized OHLCV candles."""

    _ASIA_ZONE = ZoneInfo("Asia/Tokyo")
    _LONDON_ZONE = ZoneInfo("Europe/London")
    _NEW_YORK_ZONE = ZoneInfo("America/New_York")

    def windows_for_date(self, date: datetime) -> tuple[SessionWindow, ...]:
        """Return DST-correct windows for the date containing ``date``."""
        day = date.astimezone(UTC).date()
        return (
            self._window(SessionKind.ASIAN, day, self._ASIA_ZONE, time(8), time(16)),
            self._window(
                SessionKind.LONDON, day, self._LONDON_ZONE, time(8), time(16, 30)
            ),
            self._window(
                SessionKind.NEW_YORK, day, self._NEW_YORK_ZONE, time(8), time(17)
            ),
        )

    def classify(self, timestamp: datetime) -> SessionKind:
        """Classify a timestamp using timezone-aware local session boundaries."""
        timestamp = self._utc(timestamp)
        windows = self.windows_for_date(timestamp)
        london = next(window for window in windows if window.kind == SessionKind.LONDON)
        new_york = next(
            window for window in windows if window.kind == SessionKind.NEW_YORK
        )
        if london.contains(timestamp) and new_york.contains(timestamp):
            return SessionKind.LONDON_NEW_YORK_OVERLAP
        for window in windows:
            if window.contains(timestamp):
                return window.kind
        return SessionKind.CLOSED

    def build_context(
        self,
        candles: pd.DataFrame,
        timestamp: datetime | None = None,
        *,
        atr: Decimal | None = None,
        equal_tolerance: Decimal = Decimal("0.15"),
        news_blackout: bool = False,
    ) -> SessionContext:
        """Calculate session ranges and sweep events from OHLCV candles."""
        if candles.empty:
            current = self._utc(timestamp or datetime.now(UTC))
            return SessionContext(
                current, self.classify(current), news_blackout=news_blackout
            )
        required = {"open", "high", "low", "close"}
        missing = required.difference(candles.columns)
        if missing:
            raise ValueError(f"session candles missing columns: {sorted(missing)}")
        candle_times = self._times(candles)
        current = self._utc(timestamp or candle_times.iloc[-1].to_pydatetime())
        windows = self.windows_for_date(current)
        metrics = tuple(
            self._metrics(candles, window, atr=atr, equal_tolerance=equal_tolerance)
            for window in windows
        )
        sweeps = self._sweeps(candles, metrics, windows)
        return SessionContext(
            timestamp=current,
            current_session=self.classify(current),
            windows=windows,
            metrics=metrics,
            sweeps=sweeps,
            news_blackout=news_blackout,
        )

    def _metrics(
        self,
        candles: pd.DataFrame,
        window: SessionWindow,
        *,
        atr: Decimal | None,
        equal_tolerance: Decimal,
    ) -> SessionMetrics:
        times = self._times(candles)
        rows = candles.loc[(times >= window.starts_at) & (times < window.ends_at)]
        if rows.empty:
            return SessionMetrics(window.kind, atr=atr)
        high = Decimal(str(rows["high"].max()))
        low = Decimal(str(rows["low"].min()))
        tolerance = (atr or Decimal("0")) * equal_tolerance
        highs = tuple(Decimal(str(value)) for value in rows["high"])
        lows = tuple(Decimal(str(value)) for value in rows["low"])
        equal_highs = self._equal_levels(highs, tolerance)
        equal_lows = self._equal_levels(lows, tolerance)
        return SessionMetrics(
            session=window.kind,
            high=high,
            low=low,
            open=Decimal(str(rows["open"].iloc[0])),
            range_points=high - low,
            atr=atr,
            equal_highs=equal_highs,
            equal_lows=equal_lows,
            compressed=bool(atr and atr > 0 and high - low < atr * Decimal("1.2")),
        )

    def _sweeps(
        self,
        candles: pd.DataFrame,
        metrics: tuple[SessionMetrics, ...],
        windows: tuple[SessionWindow, ...],
    ) -> tuple[SessionSweepEvent, ...]:
        asian = next(
            (item for item in metrics if item.session == SessionKind.ASIAN), None
        )
        sweep_windows = tuple(
            window
            for window in windows
            if window.kind in {SessionKind.LONDON, SessionKind.NEW_YORK}
        )
        if (
            asian is None
            or asian.high is None
            or asian.low is None
            or not sweep_windows
        ):
            return ()
        times = self._times(candles)
        rows = candles.loc[
            times.map(
                lambda timestamp: any(
                    window.contains(timestamp.to_pydatetime())
                    for window in sweep_windows
                )
            )
        ]
        events: list[SessionSweepEvent] = []
        for ts_raw, (_, row) in zip(times, rows.iterrows(), strict=False):
            timestamp = ts_raw.to_pydatetime()
            high, low, close = (
                Decimal(str(row[column])) for column in ("high", "low", "close")
            )
            if high > asian.high and close <= asian.high:
                events.append(
                    SessionSweepEvent(
                        SessionKind.ASIAN, "BEARISH", asian.high, high, timestamp
                    )
                )
            if low < asian.low and close >= asian.low:
                events.append(
                    SessionSweepEvent(
                        SessionKind.ASIAN, "BULLISH", asian.low, low, timestamp
                    )
                )
        return tuple(events)

    @staticmethod
    def _equal_levels(
        values: tuple[Decimal, ...], tolerance: Decimal
    ) -> tuple[Decimal, ...]:
        if tolerance <= 0:
            return ()
        levels: list[Decimal] = []
        for value in values:
            if any(abs(value - level) <= tolerance for level in levels):
                levels.append(value)
        return tuple(levels)

    @staticmethod
    def _window(
        kind: SessionKind,
        day: date,
        zone: ZoneInfo,
        starts: time,
        ends: time,
    ) -> SessionWindow:
        start = datetime.combine(day, starts, tzinfo=zone).astimezone(UTC)
        end = datetime.combine(day, ends, tzinfo=zone).astimezone(UTC)
        return SessionWindow(kind, start, end, str(zone))

    @staticmethod
    def _utc(timestamp: datetime) -> datetime:
        if timestamp.tzinfo is None:
            raise ValueError("session timestamps must be timezone-aware")
        return timestamp.astimezone(UTC)

    @staticmethod
    def _times(candles: pd.DataFrame) -> pd.Series:
        if "open_time" in candles.columns:
            return pd.to_datetime(candles["open_time"], utc=True)
        if isinstance(candles.index, pd.DatetimeIndex):
            return pd.Series(candles.index, index=candles.index).dt.tz_convert(UTC)
        raise ValueError("session candles require an open_time column or DatetimeIndex")
