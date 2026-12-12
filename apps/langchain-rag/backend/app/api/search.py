"""Service-to-service retrieval endpoint.

项目三 Agent 通过 POST /api/search 复用本项目的双路召回、RRF、精排与
版本硬过滤，不再重复实现一套检索。鉴权使用服务令牌（X-Service-Token），
与用户 JWT 分离；该接口只读，不写数据库。
"""

from __future__ import annotations

import asyncio
import hmac
import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Request

from app.config import settings
from app.rag.guard import check_intent_async
from app.rag.retriever import retrieve_documents
from app.rag.trace import new_trace_id, write_trace
from app.rag.vector_store import get_chunk_count
from app.rag.versioning import VersionScope, resolve_version_scope
from app.schemas.search import SearchHit, SearchRequest, SearchResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/search", tags=["Search"])


def require_service_token(request: Request) -> None:
    """校验 X-Service-Token；未配置时 fail-closed，缺失/错误返回 403。"""
    configured = (settings.rag_service_token or "").strip()
    if not configured:
        raise HTTPException(
            status_code=503,
            detail="RAG_SERVICE_TOKEN 未配置，检索接口不可用",
        )
    provided = request.headers.get("X-Service-Token", "")
    if not provided or not hmac.compare_digest(provided, configured):
        raise HTTPException(status_code=403, detail="服务令牌无效")


def _score_of(doc: dict) -> float:
    score = doc.get("final_score")
    if score is None:
        score = doc.get("score")
    try:
        return round(float(score or 0.0), 4)
    except (TypeError, ValueError):
        return 0.0


def _to_hit(doc: dict, rank: int, mode: str) -> SearchHit:
    meta = doc.get("metadata") or {}
    content = str(doc.get("content") or "")
    return SearchHit(
        rank=rank,
        doc_id=str(meta.get("document_id") or meta.get("doc_id") or ""),
        source=str(meta.get("document_name") or meta.get("source") or ""),
        content=content,
        parent_content=str(meta.get("parent_text") or content),
        score=_score_of(doc),
        retrieval=str(doc.get("retrieval") or mode),
        version=str(meta.get("version") or ""),
        section=str(
            meta.get("section") or meta.get("parent_chunk_id") or ""
        ),
        document_id=meta.get("document_id"),
        document_name=str(meta.get("document_name") or ""),
        chunk_id=str(meta.get("chunk_id") or ""),
        parent_chunk_id=str(meta.get("parent_chunk_id") or ""),
        chunk_index=meta.get("chunk_index"),
        child_index=meta.get("child_index"),
        doc_type=str(meta.get("doc_type") or ""),
        is_active=bool(meta.get("is_active_int", 1)),
        versioned=bool(meta.get("versioned_int")),
        effective_from_ts=meta.get("effective_from_ts"),
        effective_to_ts=meta.get("effective_to_ts"),
        dense_score=doc.get("dense_score"),
        rrf_score=doc.get("rrf_score"),
        bm25_rank=doc.get("bm25_rank"),
        rerank_score=doc.get("rerank_score"),
        rerank_rank=doc.get("rerank_rank"),
        rerank_fallback=doc.get("rerank_fallback"),
        metadata=meta,
    )


def _resolve_scope(request: SearchRequest) -> VersionScope:
    if request.version_mode == "current":
        return VersionScope("current", labels=("current",))
    if request.version_mode == "versions":
        if not request.versions:
            raise HTTPException(
                status_code=400,
                detail="version_mode=versions 时 versions 不能为空",
            )
        versions = tuple(sorted({str(v) for v in request.versions if v}))
        return VersionScope("versions", versions, ("explicit",))
    return resolve_version_scope(request.query)


@router.post("", response_model=SearchResponse)
async def search(
    request: SearchRequest,
    http_request: Request,
    _: None = Depends(require_service_token),
):
    started = time.perf_counter()
    trace_id = http_request.headers.get("X-Trace-Id") or new_trace_id()

    # 安全意图拦截：注入/越权/动作请求不进入检索。
    if settings.guard_enabled:
        decision = await check_intent_async(request.query)
        if decision.blocked:
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            write_trace(
                {
                    "trace_id": trace_id,
                    "endpoint": "/api/search",
                    "query": request.query,
                    "blocked": True,
                    "reason": f"unsafe_intent:{decision.intent}",
                    "latency_ms": {"total": elapsed},
                }
            )
            return SearchResponse(
                query=request.query,
                mode=request.mode,
                top_k=request.top_k,
                visibility=request.visibility,
                blocked=True,
                unsafe=True,
                reason=f"unsafe_intent:{decision.intent}",
                trace_id=trace_id,
                latency_ms={"retrieval": 0, "total": elapsed},
            )

    scope = _resolve_scope(request)
    prefixes = tuple(
        prefix.strip()
        for prefix in (request.source_prefixes or [])
        if prefix and prefix.strip()
    )
    # 有前缀过滤时多取候选，避免过滤后不足 top_k。
    retrieval_top_k = max(request.top_k, 20) if prefixes else request.top_k
    try:
        docs = await asyncio.to_thread(
            retrieve_documents,
            request.query,
            retrieval_top_k,
            request.mode,
            scope,
            request.visibility,
        )
    except Exception as exc:  # noqa: BLE001 - 统一降级为可解释 503
        logger.warning("search failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=503,
            detail={
                "error": "knowledge_unavailable",
                "message": "检索服务暂不可用，请稍后重试或转人工",
            },
        ) from exc

    if prefixes:
        def _source(doc: dict) -> str:
            meta = doc.get("metadata") or {}
            return str(meta.get("document_name") or meta.get("source") or "")

        docs = [doc for doc in docs if _source(doc).startswith(prefixes)]
        docs = docs[: request.top_k]

    retrieval_ms = round((time.perf_counter() - started) * 1000, 2)
    hits = [
        _to_hit(doc, index + 1, request.mode)
        for index, doc in enumerate(docs)
    ]
    if request.min_score > 0:
        hits = [hit for hit in hits if hit.score >= request.min_score]
        for index, hit in enumerate(hits):
            hit.rank = index + 1

    try:
        empty_kb = get_chunk_count() == 0
    except Exception:  # noqa: BLE001
        empty_kb = False

    elapsed = round((time.perf_counter() - started) * 1000, 2)
    version_scope = {
        "mode": scope.mode,
        "versions": list(scope.versions),
        "labels": list(scope.labels),
    }
    write_trace(
        {
            "trace_id": trace_id,
            "endpoint": "/api/search",
            "query": request.query,
            "mode": request.mode,
            "top_k": request.top_k,
            "visibility": request.visibility,
            "version_scope": version_scope,
            "hit_count": len(hits),
            "latency_ms": {"retrieval": retrieval_ms, "total": elapsed},
            "blocked": False,
        }
    )

    return SearchResponse(
        query=request.query,
        mode=request.mode,
        top_k=request.top_k,
        visibility=request.visibility,
        version_scope=version_scope,
        hits=hits,
        reason="empty_kb" if empty_kb else "ok",
        empty_kb=empty_kb,
        trace_id=trace_id,
        latency_ms={"retrieval": retrieval_ms, "total": elapsed},
    )
