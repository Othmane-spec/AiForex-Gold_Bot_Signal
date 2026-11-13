"""Chronological model evaluation."""

from collections.abc import Sequence
from decimal import Decimal
from typing import Any, Protocol

from app.learning.types import Dataset, EvaluationResult


class Classifier(Protocol):
    """Minimal classifier contract for optional ML libraries."""

    def fit(self, features: Sequence[dict[str, float]], labels: Sequence[str]) -> Any:
        """Fit on the training partition."""

    def predict(self, features: Sequence[dict[str, float]]) -> Sequence[str]:
        """Predict labels for the test partition."""


class LearningEvaluator:
    """Evaluate models without random splits or train/test overlap."""

    def evaluate(
        self,
        model: Classifier,
        dataset: Dataset,
        train_ratio: float = 0.7,
        validation_ratio: float = 0.0,
    ) -> EvaluationResult:
        """Fit chronologically and score on later unseen samples."""
        if not 0 < train_ratio < 1 or not 0 <= validation_ratio < 1:
            raise ValueError("train and validation ratios are invalid")
        if train_ratio + validation_ratio >= 1:
            raise ValueError("train and validation ratios must leave a test set")
        train_end = int(len(dataset.samples) * train_ratio)
        validation_end = train_end + int(len(dataset.samples) * validation_ratio)
        if train_end == 0 or validation_end == len(dataset.samples):
            raise ValueError("dataset must contain train and test samples")
        train = dataset.samples[:train_end]
        validation = dataset.samples[train_end:validation_end]
        test = dataset.samples[validation_end:]
        model.fit(
            [sample.features for sample in train],
            [sample.label for sample in train],
        )
        predictions = model.predict([sample.features for sample in test])
        correct = sum(
            prediction == sample.label
            for prediction, sample in zip(predictions, test, strict=True)
        )
        return EvaluationResult(
            accuracy=Decimal(correct) / Decimal(len(test)),
            train_samples=len(train),
            test_samples=len(test),
            validation_samples=len(validation),
        )
