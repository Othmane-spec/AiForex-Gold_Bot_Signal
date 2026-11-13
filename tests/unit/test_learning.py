"""Learning pipeline and governance tests."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.learning.dataset_builder import DatasetBuilder
from app.learning.drift import detect_feature_drift
from app.learning.evaluator import LearningEvaluator
from app.learning.model_registry import ModelRegistry
from app.learning.types import ClosedTrade


def _trades() -> list[ClosedTrade]:
    start = datetime(2026, 1, 1, tzinfo=UTC)
    return [
        ClosedTrade(
            start + timedelta(days=index),
            Decimal(str(pnl)),
            Decimal(str(pnl)),
            {"rsi": float(index)},
        )
        for index, pnl in enumerate([1, -1, 0, 2, -2])
    ]


class EchoClassifier:
    def fit(self, features: object, labels: list[str]) -> None:
        self._label = labels[0]

    def predict(self, features: object) -> list[str]:
        return [self._label] * 2


def test_dataset_is_labeled_and_sorted_chronologically() -> None:
    dataset = DatasetBuilder().build("dataset-1", list(reversed(_trades())))

    assert [sample.label for sample in dataset.samples] == [
        "WIN",
        "LOSS",
        "BREAK EVEN",
        "WIN",
        "LOSS",
    ]
    assert dataset.samples[0].closed_at < dataset.samples[-1].closed_at
    assert len(dataset.metadata["fingerprint"]) == 64


def test_evaluator_uses_chronological_train_test_split() -> None:
    dataset = DatasetBuilder().build("dataset-1", _trades())

    result = LearningEvaluator().evaluate(EchoClassifier(), dataset)

    assert result.train_samples == 3
    assert result.test_samples == 2


def test_registry_requires_human_approval_before_staging() -> None:
    dataset = DatasetBuilder().build("dataset-1", _trades())
    evaluation = LearningEvaluator().evaluate(EchoClassifier(), dataset)
    registry = ModelRegistry()
    registry.register("model-1", dataset.version, evaluation)

    with pytest.raises(ValueError, match="human-approved"):
        registry.promote_staging("model-1")
    approved = registry.approve("model-1", "operator-42")
    staging = registry.promote_staging("model-1")

    assert approved.status == "APPROVED"
    assert staging.status == "STAGING"
    assert staging.approved_by == "operator-42"


def test_registry_rolls_back_staging_model() -> None:
    dataset = DatasetBuilder().build("dataset-1", _trades())
    evaluation = LearningEvaluator().evaluate(EchoClassifier(), dataset)
    registry = ModelRegistry()
    registry.register("model-1", dataset.version, evaluation)
    registry.approve("model-1", "operator-42")
    registry.promote_staging("model-1")

    rolled_back = registry.rollback("model-1")

    assert rolled_back.status == "ROLLED_BACK"


def test_drift_detector_reports_feature_shift() -> None:
    dataset = DatasetBuilder().build("dataset-1", _trades())
    shifted = [
        sample.__class__(
            sample.closed_at,
            sample.label,
            sample.r_multiple,
            {"rsi": 100.0},
        )
        for sample in dataset.samples
    ]

    report = detect_feature_drift(dataset.samples, shifted)

    assert report.drifted
    assert report.drifted_features == ("rsi",)
