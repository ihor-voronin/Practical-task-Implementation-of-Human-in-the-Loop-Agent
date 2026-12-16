"""Retrieval and latency metrics."""

from __future__ import annotations

import math
from collections.abc import Collection, Sequence
from dataclasses import dataclass


def recall_at_k(retrieved: Sequence[str], relevant: Collection[str], k: int) -> float:
    """Share of the relevant items found in the first k results."""
    if not relevant:
        raise ValueError("relevant must not be empty")
    found = set(retrieved[:k]) & set(relevant)
    return len(found) / len(set(relevant))


def precision_at_k(retrieved: Sequence[str], relevant: Collection[str], k: int) -> float:
    """Share of the first k results that are relevant.

    Always divided by k, even if fewer results came back.
    """
    if k <= 0:
        raise ValueError("k must be positive")
    relevant_set = set(relevant)
    return sum(1 for item in retrieved[:k] if item in relevant_set) / k


def hit_at_k(retrieved: Sequence[str], relevant: Collection[str], k: int) -> float:
    """1.0 if there is a relevant item in the first k results."""
    relevant_set = set(relevant)
    return 1.0 if any(item in relevant_set for item in retrieved[:k]) else 0.0


def reciprocal_rank(retrieved: Sequence[str], relevant: Collection[str]) -> float:
    """1 / rank of the first relevant result, 0 if none."""
    relevant_set = set(relevant)
    for rank, item in enumerate(retrieved, start=1):
        if item in relevant_set:
            return 1.0 / rank
    return 0.0


def mean(values: Sequence[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def percentile(values: Sequence[float], q: float) -> float:
    """Percentile with linear interpolation, q in [0, 100]."""
    if not values:
        raise ValueError("values must not be empty")
    if not 0 <= q <= 100:
        raise ValueError("q must be between 0 and 100")
    ordered = sorted(values)
    position = (len(ordered) - 1) * q / 100
    lower, upper = math.floor(position), math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)


@dataclass(frozen=True)
class LatencyStats:
    count: int
    mean: float
    p50: float
    p95: float
    max: float

    @classmethod
    def from_samples(cls, samples: Sequence[float]) -> LatencyStats:
        return cls(
            count=len(samples),
            mean=mean(samples),
            p50=percentile(samples, 50),
            p95=percentile(samples, 95),
            max=max(samples),
        )
