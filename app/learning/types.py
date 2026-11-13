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
