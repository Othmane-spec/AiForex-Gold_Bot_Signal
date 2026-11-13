"""Chronological train/test and walk-forward splits."""

from collections.abc import Iterator

import pandas as pd


def chronological_split(
    data: pd.DataFrame, train_ratio: float = 0.7
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split data chronologically without shuffling."""
    if not 0 < train_ratio < 1:
        raise ValueError("train_ratio must be between 0 and 1")
    split = int(len(data) * train_ratio)
    if split == 0 or split == len(data):
        raise ValueError("chronological split requires both partitions")
    return data.iloc[:split].copy(), data.iloc[split:].copy()


def walk_forward_splits(
    data: pd.DataFrame, train_size: int, test_size: int
) -> Iterator[tuple[pd.DataFrame, pd.DataFrame]]:
    """Yield expanding-window chronological train/test pairs."""
    if train_size <= 0 or test_size <= 0:
        raise ValueError("train_size and test_size must be positive")
    start = train_size
    while start + test_size <= len(data):
        yield data.iloc[:start].copy(), data.iloc[start : start + test_size].copy()
        start += test_size
