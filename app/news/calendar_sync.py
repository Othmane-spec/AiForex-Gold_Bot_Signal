"""Calendar Synchronization and Coordination Manager."""

import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pandas as pd
from sqlalchemy.orm import Session

from app.database.repositories import EconomicEventRepository
from app.news.fundamental_analyzer import GoldFundamentalAnalyzer
from app.news.provider import EconomicNewsProvider, ForexFactoryCalendarProvider
from app.news.risk_manager import NewsRiskManager
from app.news.types import (
    EconomicEventItem,
    GoldBias,
    ImpactLevel,
    NewsRiskAssessment,
    TriFactorScoreResult,
)

logger = logging.getLogger(__name__)


class CalendarSyncManager:
    """Coordinates calendar ingestion, fundamental analysis, and risk management."""

    def __init__(
        self,
        provider: EconomicNewsProvider | None = None,
        analyzer: GoldFundamentalAnalyzer | None = None,
        risk_manager: NewsRiskManager | None = None,
    ) -> None:
        self._provider = provider or ForexFactoryCalendarProvider()
        self._analyzer = analyzer or GoldFundamentalAnalyzer()
        self._risk_manager = risk_manager or NewsRiskManager()
        self._cached_upcoming: list[EconomicEventItem] = []
        self._last_sync: datetime | None = None
        self._coverage: tuple[datetime, datetime] | None = None

    def has_fresh_data(self, now: datetime) -> bool:
        """Return whether a recent calendar fetch completed successfully."""
        return (
            self._last_sync is not None
            and timedelta(0) <= now - self._last_sync <= timedelta(hours=1)
            and self._coverage is not None
            and self._coverage[0] <= now - timedelta(hours=4)
            and self._coverage[1] >= now + timedelta(hours=6)
        )

    def sync(self, session: Session, now: datetime | None = None) -> int:
        """Fetch fresh calendar data and persist updates in the database."""
        current_time = now or datetime.now(UTC)
        start_time = current_time - timedelta(days=2)
        end_time = current_time + timedelta(days=7)

        repo = EconomicEventRepository(session)
        try:
            fetched_items = self._provider.fetch_events(
                start_time, end_time, currency="USD"
            )
        except Exception as exc:
            logger.warning("News provider fetch failed: %s", exc)
            return 0

        upserted_count = 0
        recent_analyses = []

        for item in fetched_items:
            try:
                event_record = repo.upsert_event(
                    event_key=item.event_key,
                    title=item.title,
                    scheduled_at=item.scheduled_at,
                    impact_level=item.impact_level.value,
                    country=item.country,
                    currency=item.currency,
                    previous_value=item.previous_value,
                    previous_raw=item.previous_raw,
                    forecast_value=item.forecast_value,
                    forecast_raw=item.forecast_raw,
                    actual_value=item.actual_value,
                    actual_raw=item.actual_raw,
                    status=item.status,
                    source=item.source,
                    raw_payload=item.raw_payload,
                )
                upserted_count += 1

                # If the event was released, analyze its fundamental impact
                if item.actual_value is not None:
                    analysis = self._analyzer.analyze_event(
                        item, event_id=event_record.id, now=current_time
                    )
                    repo.record_impact_analysis(
                        event_id=event_record.id,
                        analyzed_at=current_time,
                        surprise_magnitude=analysis.surprise_magnitude,
                        fed_policy_impact=analysis.fed_policy_impact.value,
                        gold_bias=analysis.gold_bias.value,
                        fundamental_score=analysis.fundamental_score,
                        confidence_score=analysis.confidence_score,
                        narrative=analysis.narrative,
                        analysis_metadata=analysis.metadata,
                    )
                    recent_analyses.append(analysis)

            except Exception as err:
                logger.error("Failed to upsert/analyze event '%s': %s", item.title, err)

        # Update aggregate sentiment if we analyzed any events or periodically
        sentiment_summary = self._analyzer.calculate_aggregate_sentiment(
            recent_analyses, now=current_time
        )
        repo.record_sentiment(
            calculated_at=current_time,
            current_bias=sentiment_summary["current_bias"],
            net_score=sentiment_summary["net_score"],
            regime=sentiment_summary["regime"],
            sentiment_metadata=sentiment_summary.get("metadata", {}),
        )

        self._cached_upcoming = [
            item for item in fetched_items if item.scheduled_at >= current_time
        ]
        self._last_sync = current_time
        if isinstance(self._provider, ForexFactoryCalendarProvider):
            self._coverage = self._provider.coverage(current_time)
        else:
            self._coverage = start_time, end_time
        past_missing_actual = sum(
            1
            for item in fetched_items
            if item.scheduled_at < current_time and item.actual_value is None
        )
        logger.info(
            "Calendar sync complete: %d events processed, "
            "%d past events without actual value, sentiment=%s (%d)",
            upserted_count,
            past_missing_actual,
            sentiment_summary["current_bias"],
            sentiment_summary["net_score"],
        )
        return upserted_count

    def get_risk_assessment(
        self,
        current_time: datetime,
        current_spread: Decimal | None = None,
        m15_df: pd.DataFrame | None = None,
        session: Session | None = None,
    ) -> NewsRiskAssessment:
        """Evaluate if trading is allowed given news blackouts and stabilization."""
        events_to_check: list[EconomicEventItem] = []
        if session is not None:
            # Query recent window from DB
            start = current_time - timedelta(hours=4)
            end = current_time + timedelta(hours=6)
            repo = EconomicEventRepository(session)
            db_events = repo.list_in_range(start, end, currency="USD")
            for db_e in db_events:
                events_to_check.append(
                    EconomicEventItem(
                        event_key=db_e.event_key,
                        title=db_e.title,
                        scheduled_at=db_e.scheduled_at,
                        impact_level=ImpactLevel(db_e.impact_level)
                        if db_e.impact_level in ImpactLevel._value2member_map_
                        else ImpactLevel.MEDIUM,
                        country=db_e.country,
                        currency=db_e.currency,
                        previous_value=db_e.previous_value,
                        forecast_value=db_e.forecast_value,
                        actual_value=db_e.actual_value,
                        status=db_e.status,
                    )
                )
        else:
            events_to_check = self._cached_upcoming

        return self._risk_manager.assess_risk(
            events_to_check, current_time, current_spread, m15_df
        )

    def evaluate_tri_factor(
        self,
        technical_score: int,
        technical_decision: str,
        fundamental_bias: GoldBias,
        fundamental_score: int,
        news_risk: NewsRiskAssessment,
    ) -> TriFactorScoreResult:
        """Score signal with the tri-factor engine."""
        return self._risk_manager.evaluate_tri_factor(
            technical_score=technical_score,
            technical_decision=technical_decision,
            fundamental_bias=fundamental_bias,
            fundamental_score=fundamental_score,
            news_risk=news_risk,
        )
