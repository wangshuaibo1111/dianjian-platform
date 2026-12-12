"""Search API schemas for service-to-service retrieval."""

from typing import Literal

from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=5000)
    top_k: int = Field(default=5, ge=1, le=20)
    mode: Literal["dense", "hybrid", "hybrid_rerank"] = "hybrid_rerank"
    version_mode: Literal["auto", "current", "versions"] = "auto"
    versions: list[str] | None = None
    min_score: float = Field(default=0.0, ge=0.0, le=1.0)
    # 服务化检索默认只查公开知识（客户 Agent）；内部知识必须显式传 internal，
    # 由未来客服工作台的独立入口使用。默认 public 是 fail-closed。
    visibility: Literal["public", "internal"] = "public"
    # 可选：只保留文件名以这些前缀开头的文档。项目三 Agent 用它把检索
    # 限定在售后政策（POL-*），避免召回其他业务的通用知识。
    source_prefixes: list[str] | None = None


class SearchHit(BaseModel):
    rank: int
    doc_id: str = ""
    source: str = ""
    content: str = ""
    parent_content: str = ""
    score: float = 0.0
    retrieval: str = ""
    version: str = ""
    section: str = ""
    document_id: int | None = None
    document_name: str = ""
    chunk_id: str = ""
    parent_chunk_id: str = ""
    chunk_index: int | None = None
    child_index: int | None = None
    doc_type: str = ""
    is_active: bool = True
    versioned: bool = False
    effective_from_ts: int | None = None
    effective_to_ts: int | None = None
    dense_score: float | None = None
    rrf_score: float | None = None
    bm25_rank: int | None = None
    rerank_score: float | None = None
    rerank_rank: int | None = None
    rerank_fallback: bool | None = None
    metadata: dict = {}


class SearchResponse(BaseModel):
    query: str
    mode: str
    top_k: int
    visibility: str = "public"
    version_scope: dict = {}
    hits: list[SearchHit] = []
    blocked: bool = False
    unsafe: bool = False
    reason: str = "ok"
    empty_kb: bool = False
    trace_id: str = ""
    latency_ms: dict = {}
