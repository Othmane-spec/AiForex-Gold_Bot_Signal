"""Small dependency-free feature drift monitor."""

from collections.abc import Iterable

from app.learning.types import DriftReport, LabeledTrade


def detect_feature_drift(
    reference: Iterable[LabeledTrade],
    current: Iterable[LabeledTrade],
    threshold: float = 0.2,
) -> DriftReport:
    """Compare feature means and report features exceeding relative drift."""
    if threshold <= 0:
        raise ValueError("drift threshold must be positive")
    reference_rows = list(reference)
    current_rows = list(current)
    if not reference_rows or not current_rows:
        raise ValueError("drift comparison requires two non-empty datasets")
    names = set(reference_rows[0].features) | set(current_rows[0].features)
    drifted: list[str] = []
    for name in sorted(names):
        reference_mean = _mean(row.features.get(name, 0.0) for row in reference_rows)
        current_mean = _mean(row.features.get(name, 0.0) for row in current_rows)
        denominator = max(abs(reference_mean), 1e-12)
        if abs(current_mean - reference_mean) / denominator > threshold:
            drifted.append(name)
    return DriftReport(tuple(drifted), threshold)


def _mean(values: Iterable[float]) -> float:
    values = list(values)
    return sum(values) / len(values)
