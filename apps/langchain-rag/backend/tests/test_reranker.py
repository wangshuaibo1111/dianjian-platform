"""Tests for the DashScope Cross-Encoder reranker (mocked, no API calls)."""
from __future__ import annotations

import pytest

import app.rag.reranker as reranker


class _Item:
    def __init__(self, index: int, score: float):
        self.index = index
        self.relevance_score = score


class _Output:
    def __init__(self, results):
        self.results = results


class _Response:
    status_code = 200

    def __init__(self, results):
        self.output = _Output(results)

    code = ""
    message = ""


def _candidate(content: str, rrf: float = 0.5) -> dict:
    return {
        "content": content,
        "metadata": {"chunk_id": content},
        "score": rrf,
        "rrf_score": rrf,
        "final_score": rrf,
    }


def test_rerank_orders_by_score(monkeypatch):
    def fake_call(**kwargs):
        return _Response([_Item(0, 0.9), _Item(2, 0.8), _Item(1, 0.1)])

    monkeypatch.setattr(reranker.TextReRank, "call", fake_call)
    candidates = [_candidate("A"), _candidate("B"), _candidate("C")]
    out = reranker.rerank("q", candidates, top_n=3)

    assert [c["content"] for c in out] == ["A", "C", "B"]
    assert out[0]["rerank_score"] == 0.9
    assert out[0]["final_score"] == 0.9
    assert out[0]["rerank_rank"] == 1
    assert out[0]["rerank_fallback"] is False


def test_rerank_top_n_truncates(monkeypatch):
    def fake_call(**kwargs):
        return _Response([_Item(0, 0.9), _Item(1, 0.8), _Item(2, 0.7)])

    monkeypatch.setattr(reranker.TextReRank, "call", fake_call)
    candidates = [_candidate("A"), _candidate("B"), _candidate("C")]
    out = reranker.rerank("q", candidates, top_n=2)
    assert [c["content"] for c in out] == ["A", "B"]


def test_rerank_falls_back_on_error(monkeypatch):
    def fake_call(**kwargs):
        raise RuntimeError("API down")

    monkeypatch.setattr(reranker.TextReRank, "call", fake_call)
    candidates = [_candidate("A", 0.6), _candidate("B", 0.4)]
    out = reranker.rerank("q", candidates, top_n=2)

    assert [c["content"] for c in out] == ["A", "B"]
    assert all(c["rerank_fallback"] is True for c in out)
    assert out[0]["final_score"] == 0.6
    assert out[1]["final_score"] == 0.4


def test_rerank_fallback_keeps_retrieval_scale_not_raw_rrf(monkeypatch):
    """A rerank outage must not turn every question into a refusal.

    Raw RRF is ~0.02; using it as final_score would fail the 0.5 refusal
    threshold. Fallback must keep the dense/normalized retrieval score.
    """
    def fake_call(**kwargs):
        raise RuntimeError("API down")

    monkeypatch.setattr(reranker.TextReRank, "call", fake_call)
    candidates = [
        {
            "content": "A",
            "metadata": {"chunk_id": "A"},
            "score": 0.82,
            "dense_score": 0.82,
            "rrf_score": 0.032,
            "final_score": 0.032,
        },
        {
            "content": "B",
            "metadata": {"chunk_id": "B"},
            "score": 0.31,
            "dense_score": 0.31,
            "rrf_score": 0.016,
            "final_score": 0.016,
        },
    ]
    out = reranker.rerank("q", candidates, top_n=2)

    assert out[0]["final_score"] == 0.82
    assert out[1]["final_score"] == 0.31


def test_rerank_missing_score_falls_back_to_retrieval_score(monkeypatch):
    """A 200 response with no relevance_score must not use raw RRF (~0.02)."""
    def fake_call(**kwargs):
        return _Response([_Item(0, None)])

    monkeypatch.setattr(reranker.TextReRank, "call", fake_call)
    candidates = [{
        "content": "A",
        "metadata": {"chunk_id": "A"},
        "score": 0.77,
        "rrf_score": 0.03,
    }]
    out = reranker.rerank("q", candidates, top_n=1)

    assert out[0]["rerank_score"] is None
    assert out[0]["rerank_fallback"] is True
    assert out[0]["final_score"] == 0.77


def test_rerank_fill_uses_retrieval_score(monkeypatch):
    """Unscored fill candidates also keep retrieval-scale scores."""
    def fake_call(**kwargs):
        return _Response([_Item(0, 0.9)])

    monkeypatch.setattr(reranker.TextReRank, "call", fake_call)
    candidates = [
        {
            "content": "A",
            "metadata": {"chunk_id": "A"},
            "score": 0.8,
            "rrf_score": 0.03,
        },
        {
            "content": "B",
            "metadata": {"chunk_id": "B"},
            "score": 0.7,
            "rrf_score": 0.02,
        },
    ]
    out = reranker.rerank("q", candidates, top_n=2)

    assert out[0]["final_score"] == 0.9
    assert out[1]["rerank_fallback"] is True
    assert out[1]["final_score"] == 0.7


def test_rerank_empty_candidates():
    assert reranker.rerank("q", [], top_n=5) == []
