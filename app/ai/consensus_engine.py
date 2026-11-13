"""Deterministic consensus over validated provider responses."""

from dataclasses import dataclass

from app.ai.orchestrator import OrchestrationResult
from app.ai.schemas import AIResponseSchema
from app.risk.types import RiskAssessment


@dataclass(frozen=True, slots=True)
class ConsensusResult:
    """Consensus decision and explicit reason."""

    decision: str
    direction: str | None
    reason: str
    responses: tuple[AIResponseSchema, ...]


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
        """Return a candidate only when both providers independently agree."""
        if len(result.providers) < 2:
            return self._no_trade("at least two independent providers are required")
        responses = tuple(
            item.response for item in result.providers if item.response is not None
        )
        if not result.can_proceed or len(responses) != len(result.providers):
            return self._no_trade("provider failure or invalid response")
        if any(
            response.symbol != expected_symbol
            or response.timeframe != expected_timeframe
            or not self._valid_levels(response)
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
        """Create a fail-closed result."""
        return ConsensusResult("NO_TRADE", None, reason, ())
