"""Retrieval / refusal metrics for offline RAG evaluation.

Relevance is matched by substring (gold_snippets) against retrieved chunk
content. This stays stable when documents are re-indexed and chunk ids change.
"""
from __future__ import annotations

import math


def _is_relevant(text: str, gold_snippets: list[str]) -> bool:
    return any(snippet in text for snippet in gold_snippets)


def recall_at_k(
    retrieved_texts: list[str],
    gold_snippets: list[str],
    k: int = 5,
) -> float | None:
    """Fraction of gold snippets covered by the top-k retrieved chunks."""
    if not gold_snippets:
        return None
    covered = {
        snippet
        for text in retrieved_texts[:k]
        for snippet in gold_snippets
        if snippet in text
    }
    return len(covered) / len(gold_snippets)


def hit_rate_at_k(
    retrieved_texts: list[str],
    gold_snippets: list[str],
    k: int = 5,
) -> float | None:
    """1.0 if at least one gold snippet appears in top-k, else 0.0."""
    if not gold_snippets:
        return None
    return 1.0 if any(
        _is_relevant(text, gold_snippets) for text in retrieved_texts[:k]
    ) else 0.0


def all_hit_at_k(
    retrieved_texts: list[str],
    gold_snippets: list[str],
    k: int = 5,
) -> float | None:
    """1.0 if every gold snippet is covered by top-k, else 0.0."""
    if not gold_snippets:
        return None
    covered = {
        snippet
        for text in retrieved_texts[:k]
        for snippet in gold_snippets
        if snippet in text
    }
    return 1.0 if len(covered) == len(gold_snippets) else 0.0


def mrr_at_k(
    retrieved_texts: list[str],
    gold_snippets: list[str],
    k: int = 5,
) -> float | None:
    """Reciprocal rank of the first relevant chunk."""
    if not gold_snippets:
        return None
    for rank, text in enumerate(retrieved_texts[:k], start=1):
        if _is_relevant(text, gold_snippets):
            return 1.0 / rank
    return 0.0


def ndcg_at_k(
    retrieved_texts: list[str],
    gold_snippets: list[str],
    k: int = 5,
) -> float | None:
    """NDCG@k with binary relevance."""
    if not gold_snippets:
        return None
    dcg = 0.0
    for rank, text in enumerate(retrieved_texts[:k], start=1):
        if _is_relevant(text, gold_snippets):
            dcg += 1.0 / math.log2(rank + 1)
    ideal_hits = min(len(gold_snippets), k)
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, ideal_hits + 1))
    # Binary relevance at chunk level: the same gold snippet may appear in
    # several chunks (e.g. old/new policy versions), which can push DCG above
    # the snippet-based ideal. Cap at 1 so NDCG stays in its standard range.
    return min(1.0, dcg / idcg) if idcg else 0.0


def mean(values: list[float | None]) -> float | None:
    """Mean ignoring None values."""
    clean = [v for v in values if v is not None]
    return sum(clean) / len(clean) if clean else None


def percentile(values: list[float], p: float) -> float | None:
    """Nearest-rank percentile (p in [0, 100])."""
    if not values:
        return None
    ordered = sorted(values)
    idx = max(0, min(len(ordered) - 1, math.ceil(p / 100 * len(ordered)) - 1))
    return ordered[idx]
