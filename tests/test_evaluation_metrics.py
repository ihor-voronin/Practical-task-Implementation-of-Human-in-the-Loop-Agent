import pytest

from parking_bot.evaluation.metrics import (
    LatencyStats,
    hit_at_k,
    mean,
    percentile,
    precision_at_k,
    recall_at_k,
    reciprocal_rank,
)

RETRIEVED = ["faq", "rules", "location", "rules", "payment-methods"]


def test_recall_at_k():
    assert recall_at_k(RETRIEVED, ["location"], 1) == 0.0
    assert recall_at_k(RETRIEVED, ["location"], 3) == 1.0
    assert recall_at_k(RETRIEVED, ["location", "general-info"], 5) == 0.5


def test_recall_requires_relevant_items():
    with pytest.raises(ValueError):
        recall_at_k(RETRIEVED, [], 3)


def test_precision_at_k_counts_every_relevant_chunk():
    assert precision_at_k(RETRIEVED, ["rules"], 1) == 0.0
    assert precision_at_k(RETRIEVED, ["rules"], 4) == 0.5
    assert precision_at_k(RETRIEVED, ["faq", "rules"], 2) == 1.0


def test_precision_divides_by_k_even_with_fewer_results():
    assert precision_at_k(["rules"], ["rules"], 4) == 0.25
    with pytest.raises(ValueError):
        precision_at_k(RETRIEVED, ["rules"], 0)


def test_hit_rate_and_reciprocal_rank():
    assert hit_at_k(RETRIEVED, ["location"], 2) == 0.0
    assert hit_at_k(RETRIEVED, ["location"], 3) == 1.0
    assert reciprocal_rank(RETRIEVED, ["location"]) == pytest.approx(1 / 3)
    assert reciprocal_rank(RETRIEVED, ["missing"]) == 0.0


def test_percentile_interpolates():
    values = [1.0, 2.0, 3.0, 4.0]

    assert percentile(values, 0) == 1.0
    assert percentile(values, 50) == 2.5
    assert percentile(values, 100) == 4.0
    assert percentile([5.0], 95) == 5.0


def test_percentile_validates_input():
    with pytest.raises(ValueError):
        percentile([], 50)
    with pytest.raises(ValueError):
        percentile([1.0], 101)


def test_latency_stats_and_mean():
    stats = LatencyStats.from_samples([0.1, 0.2, 0.3])

    assert stats.count == 3
    assert stats.mean == pytest.approx(0.2)
    assert stats.p50 == pytest.approx(0.2)
    assert stats.max == 0.3
    assert mean([]) == 0.0
