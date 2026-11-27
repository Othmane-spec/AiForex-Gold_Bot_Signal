"""Deterministic consensus over validated provider responses."""

import logging
from dataclasses import dataclass, field

from app.ai.orchestrator import OrchestrationResult
from app.ai.schemas import AIResponseSchema
from app.risk.types import RiskAssessment

logger = logging.getLogger(__name__)

_PROVIDER_FAILURE_PATTERNS: tuple[str, ...] = (
    "provider failure",
    "provider timeout",
    "fallback failed",
    "empty response",
    "invalid json",
    "request failed",
    "at least two independent providers are required",
)


def _is_technical_failure(error: str | None) -> bool:
    """Return True if the provider error string indicates a technical failure."""
    if error is None:
        return False
    lower = error.lower()
    return any(pattern in lower for pattern in _PROVIDER_FAILURE_PATTERNS)


@dataclass(frozen=True, slots=True)
class ConsensusResult:
    """Consensus decision and explicit reason.

    decision values:
      - ``CANDIDATE``        – required providers validated and agreed.
      - ``NO_TRADE``         – providers rejected, conflicted, or unmet config.
      - ``PROVIDER_FAILURE`` – provider(s) unreachable or timed out.
    """

    decision: str
    direction: str | None
    reason: str
    responses: tuple[AIResponseSchema, ...] = field(default_factory=tuple)

    @property
    def is_provider_failure(self) -> bool:
        """True when the result is a technical provider failure."""
        return self.decision == "PROVIDER_FAILURE"


class ConsensusEngine:
    """Apply the fixed consensus matrix with strict policy enforcement."""

    def __init__(
        self,
        *,
        require_two_analyses: bool = True,
        allow_single_model: bool = False,
    ) -> None:
        self._require_two_analyses = require_two_analyses
        self._allow_single_model = allow_single_model

    def evaluate(
        self,
        result: OrchestrationResult,
        expected_symbol: str,
        expected_timeframe: str = "M15",
        *,
        deterministic_direction: str | None = None,
        risk_assessment: RiskAssessment | None = None,
    ) -> ConsensusResult:
        """Evaluate provider responses enforcing dual-AI or single-model policy."""
        required_analyses = (
            1 if (self._allow_single_model or not self._require_two_analyses) else 2
        )

        if len(result.providers) < required_analyses:
            return self._no_trade("at least two independent providers are required")

        failed_providers = [p for p in result.providers if p.response is None]
        valid_responses = tuple(
            p.response for p in result.providers if p.response is not None
        )

        if len(valid_responses) < required_analyses:
            all_technical = bool(failed_providers) and all(
                _is_technical_failure(p.error) for p in failed_providers
            )
            failed_names = ", ".join(p.provider for p in failed_providers)
            errors = "; ".join(
                f"{p.provider}: {p.error}" for p in failed_providers if p.error
            )
            if all_technical:
                logger.warning(
                    "AI consensus failed due to provider technical failure "
                    "(failed: %s | errors: %s)",
                    failed_names,
                    errors,
                )
                return self._provider_failure(
                    f"provider technical failure ({failed_names}): {errors}"
                )
            return self._no_trade(f"provider failure or invalid response ({errors})")

        # If one provider failed but single-model degradation is explicitly allowed
        # and at least one valid response exists, log the degradation and evaluate it.
        if failed_providers:
            failed_names = ", ".join(p.provider for p in failed_providers)
            logger.warning(
                "AI consensus degrading to %d valid response(s) because single-model "
                "mode is allowed (failed: %s)",
                len(valid_responses),
                failed_names,
            )

        responses = valid_responses
        if any(
            response.symbol != expected_symbol
            or response.timeframe != expected_timeframe
            for response in responses
        ):
            return self._no_trade("symbol, timeframe, or levels are invalid")

        directions = {response.direction for response in responses}
        decisions = {response.decision for response in responses}
        if len(directions) != 1 or directions == {"NEUTRAL"}:
            return self._no_trade("provider directions conflict or are neutral")
        if decisions != {"VALIDATE"}:
            return self._no_trade("provider decision is not VALIDATE")
        direction = next(iter(directions))
        if direction not in {"BUY", "SELL"}:
            return self._no_trade("provider direction is not tradable")
        if any(not self._valid_levels(response) for response in responses):
            return self._no_trade("symbol, timeframe, or levels are invalid")
        if deterministic_direction is not None and direction != deterministic_direction:
            return self._no_trade("AI consensus conflicts with deterministic strategy")
        if risk_assessment is not None and not risk_assessment.accepted:
            return self._no_trade("risk gate rejected the candidate")
        return ConsensusResult(
            decision="CANDIDATE",
            direction=direction,
            reason=(
                "Single-model analyst response validated"
                if len(responses) == 1
                else "Independent analyst responses agreed"
            ),
            responses=responses,
        )

    @staticmethod
    def _valid_levels(response: AIResponseSchema) -> bool:
        """Check basic directional level invariants before risk validation."""
        entry_min = response.entry_zone.min
        entry_max = response.entry_zone.max
        if entry_min > entry_max:
            return False
        if response.direction == "BUY":
            return response.stop_loss < entry_min and response.take_profit > entry_max
        if response.direction == "SELL":
            return response.stop_loss > entry_max and response.take_profit < entry_min
        return False

    @staticmethod
    def _no_trade(reason: str) -> ConsensusResult:
        """Create a deliberate fail-closed result."""
        return ConsensusResult("NO_TRADE", None, reason, ())

    @staticmethod
    def _provider_failure(reason: str) -> ConsensusResult:
        """Create a technical-failure result."""
        return ConsensusResult("PROVIDER_FAILURE", None, reason, ())
