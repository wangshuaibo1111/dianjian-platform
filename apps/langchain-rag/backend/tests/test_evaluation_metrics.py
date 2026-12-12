"""Tests for offline evaluation metrics."""
import pytest

from evaluation.metrics import (
    all_hit_at_k,
    hit_rate_at_k,
    mean,
    mrr_at_k,
    ndcg_at_k,
    percentile,
    recall_at_k,
)


class TestRetrievalMetrics:
    def test_recall_all_gold_covered(self):
        assert recall_at_k(["退款 15 天", "其他"], ["15 天"], k=5) == 1.0

    def test_recall_partial_gold_covered(self):
        assert recall_at_k(["退款 15 天", "其他"], ["15 天", "免运费"], k=5) == 0.5

    def test_recall_respects_k(self):
        assert recall_at_k(["x", "y", "15 天"], ["15 天"], k=2) == 0.0

    def test_recall_without_gold_is_none(self):
        assert recall_at_k(["x"], [], k=5) is None

    def test_hit_rate_any_match(self):
        assert hit_rate_at_k(["无关", "15 天"], ["15 天"], k=5) == 1.0

    def test_hit_rate_no_match(self):
        assert hit_rate_at_k(["无关"], ["15 天"], k=5) == 0.0

    def test_hit_rate_without_gold_is_none(self):
        assert hit_rate_at_k(["x"], [], k=5) is None

    def test_all_hit_partial(self):
        assert all_hit_at_k(["15 天", "其他"], ["15 天", "免运费"], k=5) == 0.0

    def test_all_hit_full(self):
        assert all_hit_at_k(["15 天 免运费", "其他"], ["15 天", "免运费"], k=5) == 1.0

    def test_mrr_first_relevant_rank(self):
        assert mrr_at_k(["无关", "15 天"], ["15 天"], k=5) == 0.5

    def test_mrr_no_relevant(self):
        assert mrr_at_k(["无关"], ["15 天"], k=5) == 0.0

    def test_ndcg_perfect_ranking(self):
        assert ndcg_at_k(["15 天", "其他"], ["15 天"], k=5) == pytest.approx(1.0)

    def test_ndcg_worse_than_perfect(self):
        perfect = ndcg_at_k(["15 天", "其他"], ["15 天"], k=5)
        later = ndcg_at_k(["其他", "15 天"], ["15 天"], k=5)
        assert later < perfect

    def test_ndcg_capped_when_snippet_repeats(self):
        """Same gold text in multiple chunks must not produce NDCG > 1."""
        score = ndcg_at_k(["15 天", "15 天", "15 天"], ["15 天"], k=3)
        assert score == 1.0


class TestHelpers:
    def test_mean_ignores_none(self):
        assert mean([1.0, None, 3.0]) == 2.0

    def test_mean_all_none(self):
        assert mean([None, None]) is None

    def test_percentile_nearest_rank(self):
        values = [10, 20, 30, 40, 50]
        assert percentile(values, 50) == 30
        assert percentile(values, 95) == 50

    def test_percentile_empty(self):
        assert percentile([], 95) is None
