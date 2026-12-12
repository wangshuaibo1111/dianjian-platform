"""接口层与工具适配层共用的稳定知识服务。"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


DEFAULT_KB_DIR = Path(__file__).resolve().parents[1] / "knowledge_base"


class KnowledgeUnavailableError(RuntimeError):
    """知识索引构建失败或没有任何文档时抛出。"""


async def initialize_knowledge_memory(
    memory,
    kb_dir: str | Path | None = None,
    require_documents: bool = False,
) -> int:
    """对外服务或对比评测前，重建或刷新落盘索引。

    接口层启动时已显式加载知识库；工具适配层与评测基线同样必须
    走这一步，否则可能悄悄用上空的或过期的索引。
    """
    count = await memory.load_knowledge_base(str(kb_dir or DEFAULT_KB_DIR))
    if getattr(memory, "index_build_failed", False):
        raise KnowledgeUnavailableError("knowledge index build failed")
    if require_documents and not getattr(memory, "documents", None):
        raise KnowledgeUnavailableError("knowledge base is empty")
    return count


@dataclass(frozen=True)
class KnowledgeHit:
    doc_id: str
    source: str
    content: str
    score: float
    retrieval: str = ""
    version: str = ""
    section: str = ""
    # 项目二返回的 parent 块；本地 FAISS 没有父块时为空。
    parent_content: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


class KnowledgeService:
    """包一层薄的纯内容门面，屏蔽向量/关键词检索的实现细节。

    检索接口与工具适配层的知识检索工具共用同一个对象，
    保证实验智能体与现有检索智能体读到同一份事实来源。
    """

    backend = "local"

    def __init__(self, memory):
        self.memory = memory

    async def search(
        self,
        query: str,
        top_k: int = 5,
        min_score: float = 0.5,
    ) -> list[KnowledgeHit]:
        if not query or not query.strip():
            return []
        safe_top_k = max(1, min(int(top_k), 20))
        safe_min_score = max(0.0, min(float(min_score), 1.0))
        documents = await self.memory.search(
            query,
            top_k=safe_top_k,
            min_score=safe_min_score,
        )
        return [self._to_hit(document) for document in documents]

    def status(self) -> dict:
        if hasattr(self.memory, "knowledge_status"):
            return {
                "status": self.memory.knowledge_status(),
                "documents": len(getattr(self.memory, "documents", []) or []),
            }
        return {"status": "unknown", "documents": 0}

    @staticmethod
    def _to_hit(document: dict[str, Any]) -> KnowledgeHit:
        metadata = document.get("metadata") or {}
        return KnowledgeHit(
            doc_id=str(metadata.get("doc_id") or ""),
            source=str(document.get("source") or ""),
            content=str(document.get("content") or ""),
            score=round(float(document.get("score") or 0.0), 4),
            retrieval=str(document.get("retrieval") or ""),
            version=str(metadata.get("version") or ""),
            section=str(metadata.get("section") or ""),
            parent_content=str(metadata.get("parent_text") or ""),
        )


def get_knowledge_service(memory=None, visibility: str | None = None):
    """按 KNOWLEDGE_BACKEND 选择本地 FAISS 或项目二 HTTP 检索。

    - local（默认）：保持原行为，单测/离线演示不依赖外部服务。
    - remote：调项目二 POST /api/search，复用双路召回+RFF+精排。
    - visibility：public=客户 Agent；internal=客服工作台内部知识搜索。
    """
    backend = os.getenv("KNOWLEDGE_BACKEND", "local").strip().lower()
    if backend == "remote":
        from knowledge.remote import RemoteKnowledgeService

        return RemoteKnowledgeService(visibility=visibility)
    return KnowledgeService(memory)
