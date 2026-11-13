"""Audit records for AI analyses."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol


class AIAuditSink(Protocol):
    """Durable destination for AI audit records."""

    def write(self, record: "AIAuditRecord") -> None:
        """Persist one metadata-only audit record."""


@dataclass(frozen=True, slots=True)
class AIAuditRecord:
    """Metadata recorded for one provider attempt."""

    provider: str
    model: str
    prompt_version: str
    occurred_at: datetime
    success: bool
    error: str | None = None


class AIAuditService:
    """In-memory audit sink until the persistence layer is connected."""

    def __init__(self, sink: AIAuditSink | None = None) -> None:
        self._records: list[AIAuditRecord] = []
        self._sink = sink

    def record(
        self,
        provider: str,
        model: str,
        prompt_version: str,
        success: bool,
        error: str | None = None,
    ) -> AIAuditRecord:
        """Record provider/model usage without storing credentials or prompts."""
        record = AIAuditRecord(
            provider=provider,
            model=model,
            prompt_version=prompt_version,
            occurred_at=datetime.now(UTC),
            success=success,
            error=error,
        )
        self._records.append(record)
        if self._sink is not None:
            self._sink.write(record)
        return record

    @property
    def records(self) -> tuple[AIAuditRecord, ...]:
        """Return an immutable snapshot of audit records."""
        return tuple(self._records)
