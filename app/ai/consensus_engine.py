"""Deterministic consensus over validated provider responses."""

import logging
from dataclasses import dataclass, field

from app.ai.orchestrator import OrchestrationResult
from app.ai.schemas import AIResponseSchema
from app.risk.types import RiskAssessment

logger = logging.getLogger(__name__)

# Reasons that indicate a technical/provider failure (not a deliberate rejection).
# When ALL failing providers match one of these patterns, we classify it as
# PROVIDER_FAILURE so the caller can apply a deterministic fallback instead of
# blocking a valid signal.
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
      - ``CANDIDATE``        – both providers agreed; signal may proceed.
      - ``NO_TRADE``         – providers were reachable but deliberately rejected.
      - ``PROVIDER_FAILURE`` – one or more providers were unreachable or returned
                               invalid content; the deterministic pipeline should
                               be used as a fallback instead of blocking the signal.
    """

    decision: str
    direction: str | None
    reason: str
    responses: tuple[AIResponseSchema, ...] = field(default_factory=tuple)

    @property
    def is_provider_failure(self) -> bool:
        """True when the result is a technical failure, not a deliberate rejection."""
        return self.decision == "PROVIDER_FAILURE"


class ConsensusEngine:
    """Apply the fixed consensus matrix without trusting confidence scores."""

    def evaluate(
        self,
        result: OrchestrationResult,
        expected_symbol: str,
        expected_timeframe: str = "M15",
        *,
        deterministic_direction: str | None = None,
        risk_assessment: RiskAssessment | None = None,
    ) -> ConsensusResult:
        """Return a candidate only when both providers independently agree.

        When a provider failure is detected (network error, timeout, invalid
        response) the method returns ``decision="PROVIDER_FAILURE"`` so that
        callers can apply a deterministic fallback rather than blocking the
        signal as if the AI had deliberately rejected it.
        """
        # --- Guard: need at least two providers configured -------------------
        if len(result.providers) < 2:
            # This is a configuration problem, not a runtime provider failure.
            return self._no_trade("at least two independent providers are required")

        # --- Classify each provider result -----------------------------------
        failed_providers = [p for p in result.providers if p.response is None]
        valid_responses = tuple(p.response for p in result.providers if p.response is not None)

        if failed_providers:
            # Determine whether every failure is technical or deliberate.
            all_technical = all(
                _is_technical_failure(p.error) for p in failed_providers
            )
            failed_names = ", ".join(p.provider for p in failed_providers)
            errors = "; ".join(
                f"{p.provider}: {p.error}" for p in failed_providers if p.error
            )
            if all_technical:
                logger.warning(
                    "AI provider technical failure — applying deterministic fallback "
                    "(failed: %s | errors: %s)",
                    failed_names,
                    errors,
                )
                return self._provider_failure(
                    f"provider technical failure ({failed_names}): {errors}"
                )
            # At least one failure is non-technical (e.g. deliberate NO_TRADE).
            return self._no_trade(f"provider failure or invalid response ({errors})")

        # --- All providers responded; validate content -----------------------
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
        if (
            deterministic_direction is not None
            and direction != deterministic_direction
        ):
            return self._no_trade("AI consensus conflicts with deterministic strategy")
        if risk_assessment is not None and not risk_assessment.accepted:
            return self._no_trade("risk gate rejected the candidate")
        return ConsensusResult(
            decision="CANDIDATE",
            direction=direction,
            reason="Independent analyst responses agreed",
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
        """Create a deliberate fail-closed result (AI said NO_TRADE)."""
        return ConsensusResult("NO_TRADE", None, reason, ())

    @staticmethod
    def _provider_failure(reason: str) -> ConsensusResult:
        """Create a technical-failure result (not a deliberate AI rejection)."""
        return ConsensusResult("PROVIDER_FAILURE", None, reason, ())
