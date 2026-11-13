"""Strategy-engine orchestration."""

from app.strategies.base_strategy import StrategyContext, StrategyDecision
from app.strategies.strategy_registry import StrategyRegistry


class StrategyEngine:
    """Evaluate one explicitly selected strategy."""

    def __init__(self, registry: StrategyRegistry) -> None:
        self._registry = registry

    def evaluate(
        self, strategy_name: str, context: StrategyContext
    ) -> StrategyDecision:
        """Delegate to a registered strategy."""
        return self._registry.get(strategy_name).evaluate(context)
