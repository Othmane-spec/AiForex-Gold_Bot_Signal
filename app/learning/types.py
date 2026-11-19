"""Learning pipeline types."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any


@dataclass(frozen=True, slots=True)
class ClosedTrade:
    """Validated closed trade used for labels."""

    closed_at: datetime
    pnl: Decimal
    r_multiple: Decimal
    features: dict[str, float]


@dataclass(frozen=True, slots=True)
class LabeledTrade:
    """Trade sample with a deterministic outcome label."""

    closed_at: datetime
    label: str
    r_multiple: Decimal
    features: dict[str, float]


@dataclass(frozen=True, slots=True)
class Dataset:
    """Chronologically ordered, versioned learning dataset."""

    version: str
    samples: tuple[LabeledTrade, ...]
    metadata: dict[str, Any]


@dataclass(frozen=True, slots=True)
class EvaluationResult:
    """Out-of-sample evaluation summary."""

    accuracy: Decimal
    train_samples: int
    test_samples: int
    validation_samples: int = 0


@dataclass(frozen=True, slots=True)
class ModelRecord:
    """Human-governed model registry record."""

    model_id: str
    dataset_version: str
    status: str
    approved_by: str | None = None
    evaluation: EvaluationResult | None = None


@dataclass(frozen=True, slots=True)
class DriftReport:
    """Feature-distribution comparison against a reference dataset."""

    drifted_features: tuple[str, ...]
    threshold: float

    @property
    def drifted(self) -> bool:
        """Return whether any monitored feature exceeded the threshold."""
        return bool(self.drifted_features)


@dataclass(frozen=True, slots=True)
class ForensicLossReport:
    """Forensic investigation of a single losing trade."""

    trade_id: str
    signal_id: str
    symbol: str
    direction: str
    strategy_name: str
    session_name: str
    opened_at: datetime
    closed_at: datetime
    entry_price: Decimal
    stop_loss: Decimal
    mfe: Decimal
    mae: Decimal
    realized_r: Decimal
    sl_distance_points: Decimal
    atr_at_entry: Decimal
    sl_to_atr_ratio: Decimal
    primary_failure_factor: str
    contributing_factors: tuple[str, ...]
    evidence: dict[str, Any]


@dataclass(frozen=True, slots=True)
class DetectedPattern:
    """Statistically validated recurring failure pattern."""

    pattern_id: str
    name: str
    description: str
    sample_support: int  # Must be >= 15 for promotion
    correlation_pct: Decimal  # % of losses matching this pattern
    is_statistically_significant: bool  # True only if sample_support >= 15
    affected_strategies: tuple[str, ...]
    affected_sessions: tuple[str, ...]
    recommendation_summary: str


@dataclass(frozen=True, slots=True)
class ParameterRecommendation:
    """Bounded strategy parameter recommendation requiring human governance."""

    recommendation_id: str
    strategy_name: str
    parameter_name: str
    current_value: Any
    recommended_value: Any
    reasoning: str
    in_sample_win_rate: Decimal
    out_of_sample_win_rate: Decimal
    in_sample_profit_factor: Decimal
    out_of_sample_profit_factor: Decimal
    requires_human_approval: bool = True
    approved: bool = False


@dataclass(frozen=True, slots=True)
class ShadowEvaluationResult:
    """Side-by-side comparison between production and candidate configuration."""

    candidate_id: str
    strategy_name: str
    total_trades: int
    production_win_rate: Decimal
    shadow_win_rate: Decimal
    production_net_r: Decimal
    shadow_net_r: Decimal
    production_profit_factor: Decimal
    shadow_profit_factor: Decimal
    net_improvement_r: Decimal
    recommended_for_promotion: bool


@dataclass(frozen=True, slots=True)
class TpSlScenarioResult:
    """Outcome of backtesting alternative Take Profit & Trailing Stop management."""

    scenario_name: str
    allocations: tuple[Decimal, Decimal, Decimal]
    sl_management_mode: str  # "IMMEDIATE_BE", "ATR_TRAILING", "M15_STRUCTURE_TRAILING"
    total_trades: int
    wins: int
    losses: int
    tp1_hit_rate: Decimal
    tp2_hit_rate: Decimal
    tp3_hit_rate: Decimal
    sl_hit_rate: Decimal
    win_rate: Decimal
    net_r: Decimal
    profit_factor: Decimal
    average_r: Decimal


@dataclass(frozen=True, slots=True)
class TpAnalyticsSummary:
    """In-depth empirical breakdown of Take Profit achievements and post-TP1 retracements."""

    total_trades: int
    tp1_hit_rate: Decimal
    tp2_hit_rate: Decimal
    tp3_hit_rate: Decimal
    sl_hit_rate: Decimal
    reversal_rate_after_tp1: Decimal
    average_mfe_r: Decimal
    average_mae_r: Decimal
    mfe_distribution: dict[str, int]
    by_strategy: list[dict[str, Any]]
    by_session: list[dict[str, Any]]
    reversal_insights: list[str]


@dataclass(frozen=True, slots=True)
class StrategyBenchmark:
    """Empirical multi-strategy comparison across sessions and regimes."""

    strategy_name: str
    total_trades: int
    wins: int
    losses: int
    win_rate: Decimal
    realized_r: Decimal
    average_r: Decimal
    profit_factor: Decimal
    tp1_hit_rate: Decimal
    tp2_hit_rate: Decimal
    best_session: str
    worst_session: str
    optimal_regime: str
    recurrent_weakness: str


@dataclass(frozen=True, slots=True)
class ScoreCalibrationBucket:
    """Calibration cohort for confidence/confluence scores."""

    score_range: str
    total_signals: int
    win_rate: Decimal
    average_r: Decimal
    profit_factor: Decimal


@dataclass(frozen=True, slots=True)
class SignalQualityReport:
    """Statistical evaluation of confluence score reliability and risk filter rejections."""

    buckets: tuple[ScoreCalibrationBucket, ...]
    correlation_coefficient: Decimal
    total_evaluated: int
    rejections_by_reason: dict[str, int]
    recommendation: str


