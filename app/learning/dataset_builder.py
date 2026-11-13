"""Versioned chronological dataset construction."""

import hashlib
import json
from datetime import UTC
from decimal import Decimal

from app.learning.labeling import label_trade
from app.learning.types import ClosedTrade, Dataset


class DatasetBuilder:
    """Build datasets only from validated closed trades."""

    def build(
        self,
        version: str,
        trades: list[ClosedTrade],
        break_even_tolerance: Decimal = Decimal("0"),
    ) -> Dataset:
        """Sort by closure time, label, and return a reproducible dataset."""
        if not version.strip():
            raise ValueError("dataset version must not be empty")
        if break_even_tolerance < 0:
            raise ValueError("break-even tolerance cannot be negative")
        ordered = sorted(trades, key=lambda trade: trade.closed_at)
        if any(trade.closed_at.tzinfo is None for trade in ordered):
            raise ValueError("closed trade timestamps must be timezone-aware")
        if any(
            trade.closed_at.utcoffset() != UTC.utcoffset(None)
            for trade in ordered
        ):
            raise ValueError("closed trade timestamps must be UTC")
        samples = tuple(label_trade(trade, break_even_tolerance) for trade in ordered)
        fingerprint = hashlib.sha256(
            json.dumps(
                [
                    {
                        "closed_at": sample.closed_at.isoformat(),
                        "label": sample.label,
                        "r_multiple": str(sample.r_multiple),
                        "features": sample.features,
                    }
                    for sample in samples
                ],
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()
        return Dataset(
            version=version,
            samples=samples,
            metadata={
                "sample_count": len(samples),
                "break_even_tolerance": str(break_even_tolerance),
                "fingerprint": fingerprint,
            },
        )
