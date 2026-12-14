"""Agent 管理后台 → RAG 知识管理接口（服务令牌）。

知识引擎仍在项目二服务中；Agent 通过这个模块把它作为“知识模块”管理，
不把 RAG 引擎代码搬进 Agent 进程。
"""

from __future__ import annotations

import os

import httpx

DEFAULT_RAG_BASE_URL = "http://127.0.0.1:8001"


class KnowledgeAdminError(RuntimeError):
    """知识管理接口不可用或返回错误。"""


class RemoteKnowledgeAdminClient:
    def __init__(
        self,
        base_url: str | None = None,
        service_token: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        timeout: float = 120.0,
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
        self.transport = transport
        self.timeout = timeout

    def _headers(self) -> dict:
        token = (self.service_token or "").strip()
        if not token:
            raise KnowledgeAdminError("RAG_SERVICE_TOKEN 未配置")
        return {"X-Service-Token": token}

    async def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=self.base_url,
            timeout=self.timeout,
            transport=self.transport,
            trust_env=False,
        )

    @staticmethod
    def _raise(response: httpx.Response) -> None:
        if response.is_success:
            return
        try:
            detail = response.json().get("detail")
        except ValueError:
            detail = response.text
        raise KnowledgeAdminError(
            f"知识管理接口失败（HTTP {response.status_code}）：{detail}"
        )

    async def list_documents(
        self,
        *,
        visibility: str = "",
        page: int = 1,
        page_size: int = 50,
    ) -> dict:
        params = {"page": page, "page_size": page_size}
        if visibility:
            params["visibility"] = visibility
        async with await self._client() as client:
            response = await client.get(
                "/api/service/knowledge/documents",
                headers=self._headers(),
                params=params,
            )
        self._raise(response)
        return response.json()

    async def upload_document(
        self,
        *,
        filename: str,
        content: bytes,
        content_type: str = "application/octet-stream",
        visibility: str = "internal",
        doc_type: str = "general",
        version: str = "v1",
        is_active: bool = True,
        effective_from: str | None = None,
        effective_to: str | None = None,
    ) -> dict:
        data = {
            "visibility": visibility,
            "doc_type": doc_type,
            "version": version,
            "is_active": "true" if is_active else "false",
        }
        if effective_from:
            data["effective_from"] = effective_from
        if effective_to:
            data["effective_to"] = effective_to
        async with await self._client() as client:
            response = await client.post(
                "/api/service/knowledge/documents",
                headers=self._headers(),
                files={"file": (filename, content, content_type)},
                data=data,
            )
        self._raise(response)
        return response.json()

    async def delete_document(self, document_id: int) -> dict:
        async with await self._client() as client:
            response = await client.delete(
                f"/api/service/knowledge/documents/{document_id}",
                headers=self._headers(),
            )
        self._raise(response)
        return response.json()

    async def reindex_document(self, document_id: int) -> dict:
        async with await self._client() as client:
            response = await client.post(
                f"/api/service/knowledge/documents/{document_id}/reindex",
                headers=self._headers(),
            )
        self._raise(response)
        return response.json()


def get_knowledge_admin_client() -> RemoteKnowledgeAdminClient:
    return RemoteKnowledgeAdminClient()
