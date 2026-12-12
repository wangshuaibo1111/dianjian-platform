"""项目二 RAG 服务的 HTTP 客户端（服务化集成）。

只调用只读检索接口 POST /api/search，不 import 项目二代码、不共享数据库。
服务间鉴权使用 X-Service-Token；不可用时抛 KnowledgeUnavailableError，
由 knowledge_rag 节点转成「知识服务暂不可用，建议转人工」。
"""

from __future__ import annotations

import os

import httpx

from knowledge.service import KnowledgeHit, KnowledgeUnavailableError
from tracing.request_context import get_request_id

DEFAULT_RAG_BASE_URL = "http://127.0.0.1:8001"


class RemoteKnowledgeService:
    backend = "remote"

    def __init__(
        self,
        base_url: str | None = None,
        service_token: str | None = None,
        timeout: httpx.Timeout | float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        visibility: str | None = None,
    ):
        self.base_url = (
            base_url
            if base_url is not None
            else os.getenv("RAG_BASE_URL", DEFAULT_RAG_BASE_URL)
        ).rstrip("/")
        self.service_token = (
            service_token
            if service_token is not None
            else os.getenv("RAG_SERVICE_TOKEN", "")
        )
        raw_prefixes = os.getenv("RAG_SOURCE_PREFIXES", "")
        self.source_prefixes = [
            prefix.strip()
            for prefix in raw_prefixes.split(",")
            if prefix.strip()
        ]
        raw_visibility = (
            visibility
            if visibility is not None
            else os.getenv("RAG_VISIBILITY", "public")
        )
        # fail-closed：只允许 public/internal，异常值退回 public。
        normalized = (raw_visibility or "").strip().lower()
        self.visibility = (
            normalized if normalized in {"public", "internal"} else "public"
        )
        self.timeout = timeout or httpx.Timeout(30.0, connect=3.0)
        self._transport = transport

    async def search(
        self,
        query: str,
        top_k: int = 5,
        min_score: float = 0.5,
        *,
        mode: str = "hybrid_rerank",
        version_mode: str = "auto",
        versions: list[str] | None = None,
    ) -> list[KnowledgeHit]:
        if not query or not query.strip():
            return []

        token = (self.service_token or "").strip()
        if not token:
            raise KnowledgeUnavailableError(
                "RAG_SERVICE_TOKEN 未配置，知识服务不可用"
            )

        headers = {
            "X-Service-Token": token,
            "Content-Type": "application/json",
        }
        trace_id = get_request_id()
        if trace_id:
            headers["X-Trace-Id"] = trace_id

        payload = {
            "query": query,
            "top_k": max(1, min(int(top_k), 20)),
            "mode": mode,
            "version_mode": version_mode,
            "min_score": min_score,
            "visibility": self.visibility,
        }
        if versions:
            payload["versions"] = list(versions)
        if self.source_prefixes:
            payload["source_prefixes"] = self.source_prefixes

        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                timeout=self.timeout,
                transport=self._transport,
                trust_env=False,
            ) as client:
                response = await client.post(
                    "/api/search", json=payload, headers=headers
                )
        except httpx.HTTPError as exc:
            raise KnowledgeUnavailableError(
                "知识服务暂不可用，请稍后重试或转人工"
            ) from exc

        if response.status_code == 401 or response.status_code == 403:
            raise KnowledgeUnavailableError("知识服务鉴权失败")
        if response.status_code == 429:
            raise KnowledgeUnavailableError("知识服务限流，请稍后重试")
        if response.status_code != 200:
            raise KnowledgeUnavailableError(
                f"知识服务暂不可用（HTTP {response.status_code}）"
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise KnowledgeUnavailableError("知识服务返回了无法解析的响应") from exc

        # 注入/越权请求被项目二拦截：按“没有可用知识”处理，由 Agent 拒答。
        if data.get("blocked") or data.get("unsafe"):
            return []

        hits: list[KnowledgeHit] = []
        for item in data.get("hits") or []:
            if not isinstance(item, dict):
                continue
            hits.append(
                KnowledgeHit(
                    doc_id=str(item.get("doc_id") or ""),
                    source=str(
                        item.get("source") or item.get("document_name") or ""
                    ),
                    content=str(item.get("content") or ""),
                    score=round(float(item.get("score") or 0.0), 4),
                    retrieval=str(item.get("retrieval") or ""),
                    version=str(item.get("version") or ""),
                    section=str(item.get("section") or ""),
                    parent_content=str(item.get("parent_content") or ""),
                )
            )
        return hits
