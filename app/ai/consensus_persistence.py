"""Persistence workflow for auditable AI consensus decisions."""

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.ai.consensus_engine import ConsensusEngine, ConsensusResult
from app.ai.orchestrator import OrchestrationResult
from app.database.repositories import SignalAnalysisRepository, SystemEventRepository
from app.logging_config import redact_secrets
from app.risk.types import RiskAssessment


@dataclass(frozen=True, slots=True)
class PersistedConsensus:
    """Consensus outcome and the number of provider analyses stored."""

    consensus: ConsensusResult
    persisted_analyses: int


class ConsensusPersistenceService:
    """Evaluate consensus and persist only sanitized, auditable metadata."""

    def __init__(self, engine: ConsensusEngine | None = None) -> None:
        self._engine = engine or ConsensusEngine()

    def evaluate_and_persist(
        self,
        orchestration: OrchestrationResult,
        session: Session,
        *,
        signal_id: UUID | None,
        expected_symbol: str,
        expected_timeframe: str = "M15",
        deterministic_direction: str | None = None,
        risk_assessment: RiskAssessment | None = None,
        occurred_at: datetime,
    ) -> PersistedConsensus:
        """Store provider outputs and one consensus event in the caller transaction."""
        consensus = self._engine.evaluate(
            orchestration,
            expected_symbol,
            expected_timeframe,
            deterministic_direction=deterministic_direction,
            risk_assessment=risk_assessment,
        )
        persisted = 0
        if signal_id is not None:
            analyses = SignalAnalysisRepository(session)
            for provider in orchestration.providers:
                if provider.response is None:
                    analyses.add(
                        signal_id=signal_id,
                        provider=provider.provider,
                        model=provider.model,
                        decision="ERROR",
                        response={
                            "error": redact_secrets(
                                provider.error or "provider returned no response"
                            )
                        },
                        created_at=occurred_at,
                    )
                    persisted += 1
                    continue
                analyses.add(
                    signal_id=signal_id,
                    provider=provider.provider,
                    model=provider.model,
                    decision=provider.response.decision,
                    response=provider.response.model_dump(mode="json"),
                    created_at=occurred_at,
                )
                persisted += 1

        metadata: dict[str, Any] = {
            "decision": consensus.decision,
            "direction": consensus.direction,
            "reason": consensus.reason,
            "provider_count": len(orchestration.providers),
            "valid_provider_count": sum(
                item.response is not None for item in orchestration.providers
            ),
        }
        SystemEventRepository(session).record(
            event_type="ai.consensus.evaluated",
            severity=("INFO" if consensus.decision == "CANDIDATE" else "WARNING"),
            message=consensus.reason,
            event_metadata=metadata,
            occurred_at=occurred_at,
        )
        return PersistedConsensus(consensus, persisted)
