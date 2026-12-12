"""Hybrid retriever — dense (ChromaDB) + sparse (BM25) with RRF fusion."""
from typing import Literal

import jieba
from langchain_community.retrievers import BM25Retriever
from langchain_core.documents import Document

from app.config import settings
from app.rag.reranker import rerank
from app.rag.vector_store import search_similar, get_all_chunks
from app.rag.versioning import (
    VersionScope,
    build_where,
    matches_metadata,
    resolve_version_scope,
)

# RRF 融合常数：排名 r 的贡献为 1/(k+r)，k 越大各排名间差异越小
RRF_K = settings.rrf_k

# BM25 索引缓存：key = 版本 scope，避免每次查询都重建倒排索引。
_bm25_cache: dict[str, BM25Retriever | None] = {}

RetrievalMode = Literal["dense", "hybrid", "hybrid_rerank"]


def build_bm25_retriever(
    scope: VersionScope | None = None,
    visibility: str | None = None,
) -> BM25Retriever | None:
    """用当前版本 scope 下的有效 chunk 构建 BM25 稀疏检索器。

    visibility 非空时只索引该可见范围的文档（public/internal）。
    返回 None 表示该 scope 下知识库为空。
    """
    scope = scope or VersionScope("current")
    chunks = [
        c for c in get_all_chunks()
        if matches_metadata(c.get("metadata"), scope, visibility=visibility)
    ]
    if not chunks:
        return None
    documents = [
        Document(page_content=c["content"], metadata=c["metadata"])
        for c in chunks
    ]
    retriever = BM25Retriever.from_documents(
        documents,
        # 默认分词按空格切，对中文无效（整段当成一个 token）；
        # 改用 jieba 分词，索引和查询用同一个函数
        preprocess_func=lambda text: jieba.lcut(text),
    )
    retriever.k = settings.retrieval_top_k
    return retriever


def get_bm25_retriever(
    scope: VersionScope | None = None,
    visibility: str | None = None,
) -> BM25Retriever | None:
    """获取指定版本 scope + 可见范围的 BM25 检索器（模块级缓存）。"""
    scope = scope or VersionScope("current")
    key = f"{scope.key()}|visibility={visibility or 'all'}"
    if key not in _bm25_cache:
        _bm25_cache[key] = build_bm25_retriever(scope, visibility)
    return _bm25_cache[key]


def invalidate_bm25_cache() -> None:
    """文档新增/删除/版本变更后调用：清空所有版本 scope 的 BM25 索引。"""
    _bm25_cache.clear()


def _max_rrf() -> float:
    """单个文档能拿到的最高 RRF 分数（稠密和 BM25 两路都排第 1）。"""
    return 2.0 / (RRF_K + 1)


def _doc_key(content: str, metadata: dict | None) -> str:
    """统一的候选文档 key。

    用 chunk_id 而不是正文：相同段落出现在不同文档/版本时不会被错误合并。
    """
    meta = metadata or {}
    return str(meta.get("chunk_id") or content)


def rrf_fusion(
    dense_items: list[tuple[str, dict, float]],
    bm25_docs: list[Document],
) -> dict[str, float]:
    """RRF（Reciprocal Rank Fusion，倒数排名融合）。

    score(doc) = Σ 1/(k + rank_i)，rank 从 1 开始，k=60。
    只依赖排名而非原始分数——稠密相似度是 0~1 的余弦值，BM25 分数
    无上界，直接加权求和会面临量纲不一致问题，RRF 天然规避。

    Returns:
        {chunk_key: rrf_score}，按分数从高到低排序（dict 保序）。
    """
    scores: dict[str, float] = {}
    for rank, (content, meta, _sim) in enumerate(dense_items):
        key = _doc_key(content, meta)
        scores[key] = scores.get(key, 0.0) + 1.0 / (RRF_K + rank + 1)
    for rank, doc in enumerate(bm25_docs):
        key = _doc_key(doc.page_content, doc.metadata)
        scores[key] = scores.get(key, 0.0) + 1.0 / (RRF_K + rank + 1)
    return dict(sorted(scores.items(), key=lambda kv: -kv[1]))


def _dense_only(
    query: str,
    top_k: int,
    scope: VersionScope,
    visibility: str | None = None,
) -> list[dict]:
    """纯向量检索（消融 baseline），同样应用版本/可见范围硬过滤。"""
    dense_items = search_similar(
        query,
        top_k=settings.retrieval_top_k,
        apply_threshold=False,
        where=build_where(scope, visibility=visibility),
    )
    results = []
    for rank, (content, meta, sim) in enumerate(dense_items):
        results.append({
            "content": content,
            "metadata": meta or {},
            "score": round(sim, 4),
            "dense_score": round(sim, 4),
            "rrf_score": round(1.0 / (RRF_K + rank + 1), 6),
            "final_score": round(sim, 4),
            "bm25_rank": None,
        })
        if len(results) >= top_k:
            break
    return results


def retrieve_documents(
    query: str,
    top_k: int | None = None,
    mode: RetrievalMode = "hybrid",
    scope: VersionScope | None = None,
    visibility: str | None = None,
) -> list[dict]:
    """混合检索：稠密（ChromaDB）+ 稀疏（BM25）+ RRF 融合。

    Args:
        mode: "dense" 纯向量；"hybrid" 双路 + RRF；
              "hybrid_rerank" 在 RRF 候选池上做 Cross-Encoder 精排。
        scope: 版本检索范围；不传时按问题自动解析（默认当前有效版本）。
        visibility: public/internal；不传时检索全部（项目二自己的知识库页面）。
            客户 Agent 必须传 public，内部文档不会进入候选池。

    Returns:
        list of {"content", "metadata", "score", "dense_score",
                 "rrf_score", "final_score", "bm25_rank"}
        - score: 0~1 相关度。稠密命中的 chunk 取余弦相似度；纯 BM25
          命中的 chunk 取归一化 RRF 分数（最大 0.5，对应 BM25 第 1 名）
        - final_score: 最终排序分数；hybrid_rerank 模式下为重排序分数
    """
    top_k = top_k or settings.final_top_k
    scope = scope or resolve_version_scope(query)

    # Explicit hybrid_rerank falls back to hybrid when rerank is disabled.
    if mode == "hybrid_rerank" and not settings.rerank_enabled:
        mode = "hybrid"

    if mode == "dense":
        return _dense_only(query, top_k, scope, visibility)
    if mode not in ("hybrid", "hybrid_rerank"):
        raise ValueError(f"未知检索模式: {mode}")

    # Rerank needs a wider pool; non-rerank modes return top_k directly.
    candidate_limit = settings.rerank_top_n if mode == "hybrid_rerank" else top_k

    # 1. 稠密检索：版本硬过滤 + 不过滤相似度阈值，全部候选交给融合阶段
    dense_items = search_similar(
        query,
        top_k=settings.retrieval_top_k,
        apply_threshold=False,
        where=build_where(scope, visibility=visibility),
    )

    # 2. 稀疏检索：BM25（按版本 scope + 可见范围缓存索引，jieba 分词）
    bm25 = get_bm25_retriever(scope, visibility)
    bm25_docs = bm25.invoke(query) if bm25 else []

    # 3. RRF 融合排序（key = chunk_id，避免相同正文被合并）
    fused = rrf_fusion(dense_items, bm25_docs)

    dense_map = {_doc_key(content, meta): (content, meta, sim)
                 for content, meta, sim in dense_items}
    bm25_map = {_doc_key(doc.page_content, doc.metadata): doc for doc in bm25_docs}
    bm25_ranks = {
        _doc_key(doc.page_content, doc.metadata): rank + 1
        for rank, doc in enumerate(bm25_docs)
    }

    results = []
    for key, rrf_score in fused.items():
        if key in dense_map:
            content, meta, sim = dense_map[key]
        else:
            # 纯 BM25 命中的 chunk：metadata 取自 BM25 文档对象
            bm25_doc = bm25_map[key]
            content, meta, sim = bm25_doc.page_content, bm25_doc.metadata, None

        # 相关度：稠密相似度优先；纯关键词命中用归一化 RRF（0~1）
        if sim is None:
            sim = round(min(1.0, rrf_score / _max_rrf()), 4)

        results.append({
            "content": content,
            "metadata": meta or {},
            "score": sim,
            "dense_score": round(dense_map[key][2], 4) if key in dense_map else None,
            "rrf_score": round(rrf_score, 6),
            # hybrid_rerank 模式下由 rerank() 覆盖为精排分数
            "final_score": sim,
            "bm25_rank": bm25_ranks.get(key),
        })
        if len(results) >= candidate_limit:
            break

    if mode == "hybrid_rerank":
        return rerank(query, results, top_n=top_k)
    return results
