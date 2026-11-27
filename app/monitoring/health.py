"""Readiness and operational health checks for external dependencies."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from time import perf_counter
from typing import Any, Protocol

from sqlalchemy import create_engine, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.database.models.entities import (
    AiModelRun,
    MarketCandle,
    NotificationDelivery,
    Signal,
)


class DependencyCheck(Protocol):
    """Dependency readiness contract."""

    def check(self) -> None:
        """Raise when a dependency is unavailable."""


@dataclass(frozen=True, slots=True)
class ReadinessReport:
    """Aggregated readiness result."""

    ready: bool
    failures: tuple[str, ...]


class ReadinessChecker:
    """Fail readiness when any required dependency is unavailable."""

    def __init__(self, dependencies: dict[str, DependencyCheck]) -> None:
        self._dependencies = dependencies

    def check(self) -> ReadinessReport:
        """Run all checks and report each failed dependency."""
        failures: list[str] = []
        for name, dependency in self._dependencies.items():
            try:
                dependency.check()
            except RuntimeError as exc:
                failures.append(f"{name}: {exc}")
        return ReadinessReport(not failures, tuple(failures))


class DatabaseReadinessCheck:
    """Verify that the configured database accepts a simple query."""

    def __init__(self, database_url: str | None) -> None:
        self._database_url = database_url

    def check(self) -> None:
        """Raise a normalized error when database configuration or access fails."""
        if not self._database_url:
            raise RuntimeError("database URL is not configured")
        engine = create_engine(self._database_url, pool_pre_ping=True)
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError as exc:
            raise RuntimeError("database is unavailable") from exc
        finally:
            engine.dispose()


@dataclass(frozen=True, slots=True)
class ComponentHealth:
    """Sanitized status of one operational subsystem."""

    name: str
    status: str  # "healthy", "degraded", "unavailable"
    detail: str
    details: dict[str, Any]


@dataclass(frozen=True, slots=True)
class OperationalHealthSnapshot:
    """Aggregated operational health across DB, MT5 data, AI, and Telegram."""

    overall_status: str  # "healthy", "degraded", "unavailable"
    checked_at: datetime
    components: tuple[ComponentHealth, ...]


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class OperationalStatusService:
    """Inspect DB-persisted telemetry for MT5, AI providers, and Telegram."""

    def __init__(self, *, max_candle_age_seconds: int = 1800) -> None:
        if max_candle_age_seconds <= 0:
            raise ValueError("max_candle_age_seconds must be positive")
        self._max_candle_age_seconds = max_candle_age_seconds

    def evaluate(
        self,
        session: Session,
        *,
        now: datetime | None = None,
    ) -> OperationalHealthSnapshot:
        """Compute sanitized operational status from the active DB session."""
        current = now or datetime.now(UTC)
        components: list[ComponentHealth] = []

        # 1. Database connectivity & query latency
        db_start = perf_counter()
        try:
            session.execute(text("SELECT 1"))
            db_latency_ms = round((perf_counter() - db_start) * 1000, 2)
            components.append(
                ComponentHealth(
                    name="database",
                    status="healthy",
                    detail="Database connection verified",
                    details={"latency_ms": db_latency_ms},
                )
            )
        except SQLAlchemyError:
            components.append(
                ComponentHealth(
                    name="database",
                    status="unavailable",
                    detail="Database connection failed",
                    details={},
                )
            )
            return OperationalHealthSnapshot(
                overall_status="unavailable",
                checked_at=current,
                components=tuple(components),
            )

        # 2. MT5 market data freshness
        latest_candle_time = session.scalar(
            select(func.max(MarketCandle.open_time)).where(
                MarketCandle.timeframe == "M15"
            )
        )
        if latest_candle_time is None:
            components.append(
                ComponentHealth(
                    name="mt5_market_data",
                    status="unavailable",
                    detail="No M15 candles persisted",
                    details={},
                )
            )
        else:
            age_seconds = max(
                0.0, (_as_utc(current) - _as_utc(latest_candle_time)).total_seconds()
            )
            mt5_status = (
                "healthy" if age_seconds <= self._max_candle_age_seconds else "degraded"
            )
            components.append(
                ComponentHealth(
                    name="mt5_market_data",
                    status=mt5_status,
                    detail=(
                        "M15 market data fresh"
                        if mt5_status == "healthy"
                        else f"M15 market data stale ({int(age_seconds)}s old)"
                    ),
                    details={
                        "latest_m15_candle_at": _as_utc(latest_candle_time).isoformat(),
                        "age_seconds": round(age_seconds, 1),
                    },
                )
            )

        # 3. AI provider runs (last 24h)
        cutoff_24h = current - timedelta(hours=24)
        ai_rows = session.execute(
            select(AiModelRun.status, func.count(AiModelRun.id))
            .where(AiModelRun.started_at >= cutoff_24h)
            .group_by(AiModelRun.status)
        ).all()
        ai_counts = {str(status): int(cnt) for status, cnt in ai_rows}
        ai_total = sum(ai_counts.values())
        ai_errors = sum(
            cnt
            for status, cnt in ai_counts.items()
            if status.upper() in {"ERROR", "FAILED", "TIMEOUT"}
        )
        ai_status = "healthy" if ai_errors == 0 else "degraded"
        components.append(
            ComponentHealth(
                name="ai_providers",
                status=ai_status,
                detail=(
                    f"{ai_total} AI runs in last 24h ({ai_errors} errors)"
                    if ai_total
                    else "No AI runs recorded in last 24h"
                ),
                details={
                    "runs_24h": ai_total,
                    "errors_24h": ai_errors,
                    "by_status": ai_counts,
                },
            )
        )

        # 4. Signal lifecycle & Telegram delivery (last 24h)
        sig_rows = session.execute(
            select(Signal.status, func.count(Signal.id))
            .where(Signal.generated_at >= cutoff_24h)
            .group_by(Signal.status)
        ).all()
        sig_counts = {str(status): int(cnt) for status, cnt in sig_rows}

        deliv_rows = session.execute(
            select(NotificationDelivery.status, func.count(NotificationDelivery.id))
            .where(NotificationDelivery.created_at >= cutoff_24h)
            .group_by(NotificationDelivery.status)
        ).all()
        deliv_counts = {str(status): int(cnt) for status, cnt in deliv_rows}
        deliv_failed = deliv_counts.get("FAILED", 0)
        tg_status = "healthy" if deliv_failed == 0 else "degraded"
        components.append(
            ComponentHealth(
                name="telegram_lifecycle",
                status=tg_status,
                detail=(
                    f"{deliv_counts.get('SENT', 0)} sent, {deliv_failed} failed (24h)"
                ),
                details={
                    "signals_24h": sig_counts,
                    "deliveries_24h": deliv_counts,
                },
            )
        )

        statuses = {c.status for c in components}
        if "unavailable" in statuses:
            overall = "degraded" if "healthy" in statuses else "unavailable"
        elif "degraded" in statuses:
            overall = "degraded"
        else:
            overall = "healthy"

        return OperationalHealthSnapshot(
            overall_status=overall,
            checked_at=current,
            components=tuple(components),
        )
