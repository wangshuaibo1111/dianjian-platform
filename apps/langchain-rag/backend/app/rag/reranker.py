"""Cross-Encoder reranking via DashScope TextReRank.

The reranker only reorders the candidate pool produced by hybrid retrieval.
It never expands the pool: if the gold chunk is not in the candidates, rerank
cannot recover it. Failures fall back to the retrieval order while keeping
retrieval-scale scores (dense cosine / normalized RRF), so the strict-refusal
threshold does not reject every question when the rerank API is unavailable.
"""
from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

from dashscope import TextReRank

from app.config import settings

logger = logging.getLogger(__name__)

# One shared executor: TextReRank.call is synchronous and may block.
_EXECUTOR = ThreadPoolExecutor(max_workers=4, thread_name_prefix="rerank")


def _retrieval_score(candidate: dict) -> float:
    """Retrieval-scale relevance (0~1), never the raw RRF value (~0.02).

    RRF is a ranking signal, not a relevance probability: using it as
    `final_score` would put every fallback candidate below the 0.5 refusal
    threshold and turn an upstream rerank outage into an all-questions
    refusal. `score` holds dense cosine or normalized BM25/RRF.
    """
    return candidate.get("score") or candidate.get("dense_score") or 0.0


def _fallback(candidates: list[dict], top_n: int, reason: str) -> list[dict]:
    """Return retrieval order, marked as fallback, with retrieval-scale scores."""
    out: list[dict] = []
    for candidate in candidates[:top_n]:
        item = dict(candidate)
        item["rerank_score"] = None
        item["rerank_rank"] = None
        item["rerank_fallback"] = True
        item["rerank_latency_ms"] = 0
        item["final_score"] = _retrieval_score(item)
        out.append(item)
    if out:
        logger.warning("rerank fallback: %s", reason)
    return out


def _index_of(item) -> int | None:
    if isinstance(item, dict):
        return item.get("index")
    return getattr(item, "index", None)


def _score_of(item) -> float | None:
    if isinstance(item, dict):
        return item.get("relevance_score")
    return getattr(item, "relevance_score", None)


def rerank(
    query: str,
    candidates: list[dict],
    top_n: int | None = None,
    model: str | None = None,
) -> list[dict]:
    """Rerank candidates with a DashScope Cross-Encoder.

    Args:
        query: user question.
        candidates: hybrid retrieval candidates, each with content/metadata.
        top_n: number of results to return (default settings.final_top_k).
        model: override settings.rerank_model for experiments.

    Returns:
        A list of candidate dicts with:
          - rerank_score: 0~1 relevance (None on fallback)
          - rerank_rank: 1-based rank
          - rerank_fallback: True when the API failed or a candidate was
            appended without a score
          - rerank_latency_ms
          - final_score: rerank_score when available, else retrieval-scale
            score (dense cosine / normalized RRF)
    """
    if not candidates:
        return []

    top_n = top_n or settings.final_top_k
    top_n = max(1, min(top_n, len(candidates)))
    model = model or settings.rerank_model
    documents = [c.get("content", "") for c in candidates]

    started = time.perf_counter()
    try:
        future = _EXECUTOR.submit(
            TextReRank.call,
            model=model,
            query=query,
            documents=documents,
            top_n=top_n,
            return_documents=False,
            api_key=settings.dashscope_api_key,
        )
        response = future.result(timeout=settings.rerank_timeout)
        elapsed = int((time.perf_counter() - started) * 1000)

        status = getattr(response, "status_code", 200)
        if status != 200:
            raise RuntimeError(
                f"DashScope rerank error {status}: "
                f"{getattr(response, 'code', '')} "
                f"{getattr(response, 'message', '')}"
            )

        results = getattr(getattr(response, "output", None), "results", None) or []
        out: list[dict] = []
        used: set[int] = set()

        for rank, item in enumerate(results):
            idx = _index_of(item)
            if idx is None or not (0 <= idx < len(candidates)) or idx in used:
                continue
            used.add(idx)
            candidate = dict(candidates[idx])
            score = _score_of(item)
            candidate["rerank_score"] = float(score) if score is not None else None
            candidate["rerank_rank"] = rank + 1
            # A 200 response can still omit relevance_score; treat that item
            # as a fallback instead of silently using the raw RRF value.
            candidate["rerank_fallback"] = score is None
            candidate["rerank_latency_ms"] = elapsed
            candidate["final_score"] = (
                candidate["rerank_score"]
                if candidate["rerank_score"] is not None
                else _retrieval_score(candidate)
            )
            out.append(candidate)
            if len(out) >= top_n:
                break

        # Some APIs return fewer than top_n results; fill with remaining RRF
        # candidates so the generation context still has top_n documents.
        if len(out) < top_n:
            for idx, candidate in enumerate(candidates):
                if idx in used:
                    continue
                item = dict(candidate)
                item["rerank_score"] = None
                item["rerank_rank"] = None
                item["rerank_fallback"] = True
                item["rerank_latency_ms"] = elapsed
                item["final_score"] = _retrieval_score(item)
                out.append(item)
                if len(out) >= top_n:
                    break

        if not out:
            raise RuntimeError("rerank returned no usable results")
        return out

    except FutureTimeout:
        return _fallback(candidates, top_n, "timeout")
    except Exception as exc:
        return _fallback(candidates, top_n, str(exc))
