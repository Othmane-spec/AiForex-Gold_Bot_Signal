"""Readiness checks for external dependencies."""

from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import create_engine, text
from sqlalchemy.exc import SQLAlchemyError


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
