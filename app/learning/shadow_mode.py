"""Shadow mode execution engine for evaluating candidate strategies safely."""

from collections.abc import Sequence
from decimal import Decimal

from app.learning.model_registry import ModelRegistry
from app.learning.types import ShadowEvaluationResult


class ShadowModeEngine:
    """Evaluates candidate strategy configurations side-by-side in isolation."""

    def __init__(self, registry: ModelRegistry | None = None) -> None:
        self._registry = registry or ModelRegistry()
        self._active_shadow_candidate: str | None = None

    def deploy_shadow_candidate(self, candidate_id: str) -> None:
        """Stage a candidate for shadow evaluation without affecting production."""
        self._active_shadow_candidate = candidate_id

    def evaluate_shadow_performance(
        self,
        candidate_id: str,
        strategy_name: str,
        production_trades_r: Sequence[Decimal],
        shadow_trades_r: Sequence[Decimal],
    ) -> ShadowEvaluationResult:
        """Compare realized R multiples between production and shadow mode."""
        total = len(production_trades_r)
        if total == 0 or len(shadow_trades_r) != total:
            raise ValueError(
                "production and shadow trade lists must be non-empty and equal length"
            )

        prod_wins = sum(1 for r in production_trades_r if r > 0)
        shadow_wins = sum(1 for r in shadow_trades_r if r > 0)

        prod_wr = (Decimal(prod_wins) / Decimal(total) * Decimal("100")).quantize(
            Decimal("0.1")
        )
        shadow_wr = (Decimal(shadow_wins) / Decimal(total) * Decimal("100")).quantize(
            Decimal("0.1")
        )

        prod_net_r = sum(production_trades_r, Decimal("0")).quantize(Decimal("0.01"))
        shadow_net_r = sum(shadow_trades_r, Decimal("0")).quantize(Decimal("0.01"))

        prod_gain = sum((r for r in production_trades_r if r > 0), Decimal("0"))
        prod_loss = abs(sum((r for r in production_trades_r if r < 0), Decimal("0")))
        prod_pf = (prod_gain / prod_loss if prod_loss > 0 else Decimal("0")).quantize(
            Decimal("0.01")
        )

        shadow_gain = sum((r for r in shadow_trades_r if r > 0), Decimal("0"))
        shadow_loss = abs(sum((r for r in shadow_trades_r if r < 0), Decimal("0")))
        shadow_pf = (
            shadow_gain / shadow_loss if shadow_loss > 0 else Decimal("0")
        ).quantize(Decimal("0.01"))

        net_improvement = (shadow_net_r - prod_net_r).quantize(Decimal("0.01"))
        recommended = net_improvement > Decimal("0") and shadow_wr >= prod_wr

        return ShadowEvaluationResult(
            candidate_id=candidate_id,
            strategy_name=strategy_name,
            total_trades=total,
            production_win_rate=prod_wr,
            shadow_win_rate=shadow_wr,
            production_net_r=prod_net_r,
            shadow_net_r=shadow_net_r,
            production_profit_factor=prod_pf,
            shadow_profit_factor=shadow_pf,
            net_improvement_r=net_improvement,
            recommended_for_promotion=recommended,
        )

    def rollback_shadow(self, candidate_id: str) -> None:
        """Immediately withdraw shadow candidate from evaluation."""
        if self._active_shadow_candidate == candidate_id:
            self._active_shadow_candidate = None
