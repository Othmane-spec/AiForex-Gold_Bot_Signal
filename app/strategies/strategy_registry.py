"""Strategy registry."""

from collections.abc import Mapping

from app.strategies.base_strategy import Strategy


class StrategyRegistry:
    """Resolve named strategies without hidden fallback behavior."""

    def __init__(self, strategies: Mapping[str, Strategy]) -> None:
        self._strategies = dict(strategies)

    def get(self, name: str) -> Strategy:
        """Return a registered strategy or raise a clear configuration error."""
        try:
            return self._strategies[name]
        except KeyError as exc:
            raise KeyError(f"strategy is not registered: {name}") from exc
