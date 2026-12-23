"""Data providers for macroeconomic events affecting XAU/USD."""

import json
import logging
import urllib.error
import urllib.request
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from app.news.types import EconomicEventItem, ImpactLevel

logger = logging.getLogger(__name__)

# Events that materially influence real yields, inflation, and the US Dollar
XAUUSD_RELEVANT_USD_KEYWORDS = (
    "CPI",
    "CONSUMER PRICE",
    "PCE",
    "NON-FARM",
    "NONFARM",
    "PAYROLLS",
    "UNEMPLOYMENT",
    "FED INTEREST RATE",
    "FOMC",
    "FEDERAL FUNDS",
    "POWELL",
    "GDP",
    "RETAIL SALES",
    "ISM MANUFACTURING",
    "ISM SERVICES",
    "JOBLESS CLAIMS",
    "TREASURY",
)


def parse_numeric_value(raw: str | None) -> Decimal | None:
    """Extract a clean Decimal from values like '3.1%', '250K', '-0.2B', '5.25%'."""
    if not raw:
        return None
    cleaned = raw.strip().replace("%", "").replace(",", "")
    multiplier = Decimal("1")
    if cleaned.endswith("K") or cleaned.endswith("k"):
        multiplier = Decimal("1000")
        cleaned = cleaned[:-1]
    elif cleaned.endswith("M") or cleaned.endswith("m"):
        multiplier = Decimal("1000000")
        cleaned = cleaned[:-1]
    elif cleaned.endswith("B") or cleaned.endswith("b"):
        multiplier = Decimal("1000000000")
        cleaned = cleaned[:-1]

    try:
        return Decimal(cleaned) * multiplier
    except (InvalidOperation, ValueError):
        return None


class EconomicNewsProvider(Protocol):
    """Protocol for pluggable economic calendar sources."""

    def fetch_events(
        self,
        start_time: datetime,
        end_time: datetime,
        currency: str = "USD",
    ) -> Sequence[EconomicEventItem]:
        """Fetch economic events within the specified time window."""


class ForexFactoryCalendarProvider:
    """Provider consuming structured Fair Economy / Forex Factory calendar feed."""

    # Official structured JSON endpoint provided by Fair Economy / Forex Factory
    FEED_URL_THIS_WEEK = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"

    def coverage(self, now: datetime) -> tuple[datetime, datetime]:
        """Bound the default weekly feed to its Sunday-to-Sunday window."""
        local = now.astimezone(ZoneInfo("America/New_York"))
        start = (local - timedelta(days=(local.weekday() + 1) % 7)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        return start, start + timedelta(days=7)

    def __init__(
        self,
        feed_url: str | None = None,
        timeout_seconds: float = 8.0,
        cache_duration: timedelta = timedelta(minutes=15),
    ) -> None:
        self._feed_url = feed_url or self.FEED_URL_THIS_WEEK
        self._timeout_seconds = timeout_seconds
        self._cache_duration = cache_duration
        self._cached_events: list[EconomicEventItem] = []
        self._last_fetch_time: datetime | None = None
        self._warned_missing_actuals = False
        self.supports_actual_values: bool | None = None

    def fetch_events(
        self,
        start_time: datetime,
        end_time: datetime,
        currency: str = "USD",
    ) -> Sequence[EconomicEventItem]:
        """Retrieve and filter USD events relevant to Gold."""
        now = datetime.now(UTC)
        if (
            self._last_fetch_time
            and (now - self._last_fetch_time) < self._cache_duration
            and self.coverage(self._last_fetch_time) == self.coverage(now)
        ):
            return self._filter_window(
                self._cached_events, start_time, end_time, currency
            )

        raw_data = self._download_feed()
        parsed = self._parse_feed_items(raw_data)
        self._cached_events = parsed
        self._last_fetch_time = now
        logger.info("Successfully fetched %d economic events from feed", len(parsed))
        return self._filter_window(parsed, start_time, end_time, currency)

    def _download_feed(self) -> list[dict[str, Any]]:
        req = urllib.request.Request(
            self._feed_url,
            headers={
                "User-Agent": "AiForexGoldSignalBot/2.0 (FundamentalNewsModule)",
                "Accept": "application/json",
            },
        )
        with urllib.request.urlopen(req, timeout=self._timeout_seconds) as resp:
            data = resp.read().decode("utf-8")
            parsed = json.loads(data)
            if isinstance(parsed, list):
                return parsed
            raise ValueError("Economic calendar response must be a list")

    @staticmethod
    def _clean_raw_value(raw: object) -> str | None:
        """Preserve numeric zero strings while rejecting None and blank values."""
        if raw is None:
            return None
        text = str(raw).strip()
        return text if text else None

    def _parse_feed_items(
        self, raw_items: list[dict[str, Any]]
    ) -> list[EconomicEventItem]:
        if raw_items:
            has_actual_key = any("actual" in item for item in raw_items)
            self.supports_actual_values = has_actual_key
            if not has_actual_key and not self._warned_missing_actuals:
                logger.warning(
                    "Economic calendar feed omits 'actual' values (%s); "
                    "schedule/blackout gating remains active, but post-release "
                    "surprise scoring requires an 'actual'-capable provider.",
                    self._feed_url,
                )
                self._warned_missing_actuals = True
        events: list[EconomicEventItem] = []
        for item in raw_items:
            title = str(item.get("title", "")).strip()
            item_country = str(item.get("country", "")).strip().upper()
            if item_country != "USD":
                continue

            impact_str = str(item.get("impact", "")).strip().upper()
            if impact_str in ("HIGH", "RED"):
                impact = ImpactLevel.HIGH
            elif impact_str in ("MEDIUM", "ORANGE"):
                impact = ImpactLevel.MEDIUM
            elif impact_str in ("LOW", "YELLOW"):
                impact = ImpactLevel.LOW
            else:
                impact = ImpactLevel.NON_ECONOMIC

            # Filter for Gold relevance
            title_upper = title.upper()
            is_relevant = any(kw in title_upper for kw in XAUUSD_RELEVANT_USD_KEYWORDS)
            if not is_relevant and impact == ImpactLevel.LOW:
                continue

            date_str = item.get("date", "")
            try:
                # Handle ISO 8601 (e.g. 2026-11-25T13:30:00-05:00 or Z)
                sched_at = datetime.fromisoformat(date_str)
                if sched_at.tzinfo is None:
                    sched_at = sched_at.replace(tzinfo=UTC)
                else:
                    sched_at = sched_at.astimezone(UTC)
            except Exception:
                continue

            slug = title_upper[:32].replace(" ", "_")
            event_key = f"USD_{slug}_{sched_at.strftime('%Y%m%d%H%M')}"
            prev_raw = self._clean_raw_value(item.get("previous"))
            fc_raw = self._clean_raw_value(item.get("forecast"))
            act_raw = self._clean_raw_value(item.get("actual"))

            prev_val = parse_numeric_value(prev_raw)
            fc_val = parse_numeric_value(fc_raw)
            act_val = parse_numeric_value(act_raw)

            status = "RELEASED" if act_raw else "SCHEDULED"

            events.append(
                EconomicEventItem(
                    event_key=event_key,
                    title=title,
                    scheduled_at=sched_at,
                    impact_level=impact,
                    country="USD",
                    currency="USD",
                    previous_value=prev_val,
                    previous_raw=prev_raw,
                    forecast_value=fc_val,
                    forecast_raw=fc_raw,
                    actual_value=act_val,
                    actual_raw=act_raw,
                    status=status,
                    source="FOREX_FACTORY",
                    raw_payload=item,
                )
            )
        return events

    def _filter_window(
        self,
        events: Sequence[EconomicEventItem],
        start_time: datetime,
        end_time: datetime,
        currency: str,
    ) -> list[EconomicEventItem]:
        filtered: list[EconomicEventItem] = []
        for e in events:
            if e.currency == currency and start_time <= e.scheduled_at <= end_time:
                filtered.append(e)
        filtered.sort(key=lambda x: x.scheduled_at)
        return filtered


class FallbackNewsProvider:
    """In-memory resilient fallback provider with static or manual calendar items."""

    def __init__(
        self, initial_events: Sequence[EconomicEventItem] | None = None
    ) -> None:
        self._events: list[EconomicEventItem] = list(initial_events or [])

    def add_event(self, event: EconomicEventItem) -> None:
        self._events.append(event)

    def fetch_events(
        self,
        start_time: datetime,
        end_time: datetime,
        currency: str = "USD",
    ) -> Sequence[EconomicEventItem]:
        return [
            e
            for e in self._events
            if e.currency == currency and start_time <= e.scheduled_at <= end_time
        ]
