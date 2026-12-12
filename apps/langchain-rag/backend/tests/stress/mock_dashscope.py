"""
Monkey-patch DashScope API calls for stress testing.

Mocks:
- DashScopeEmbeddings.embed_documents() → returns random 1024-dim vectors
- DashScopeEmbeddings.embed_query() → returns random 1024-dim vector
- ChatTongyi._agenerate() → returns a fake LLM response

Usage: Call apply_mocks() before starting Locust tests.
"""

import random
import hashlib


def _fake_embedding(text: str) -> list[float]:
    """Generate a deterministic-but-fake 1024-dim embedding for a text."""
    seed = int(hashlib.md5(text.encode()).hexdigest()[:8], 16)
    rng = random.Random(seed)
    return [rng.uniform(-1, 1) for _ in range(1024)]


def _fake_embed_documents(texts: list[str]) -> list[list[float]]:
    return [_fake_embedding(t) for t in texts]


def _fake_embed_query(text: str) -> list[float]:
    return _fake_embedding(text)


class FakeLLMResponse:
    """Simulates a ChatTongyi response."""

    def __init__(self, content: str):
        self.content = content
        self.generations = [[FakeGeneration(content)]]


class FakeGeneration:
    def __init__(self, text: str):
        self.text = text
        self.message = FakeMessage(text)


class FakeMessage:
    def __init__(self, content: str):
        self.content = content


def apply_mocks():
    """Apply monkey-patches to mock DashScope API calls."""
    import app.rag.embeddings as emb_module

    # Mock embeddings
    emb_module.DashScopeEmbeddings.embed_documents = staticmethod(_fake_embed_documents)
    emb_module.DashScopeEmbeddings.embed_query = staticmethod(_fake_embed_query)

    # Also patch the singleton instance
    emb_module._embeddings = emb_module.DashScopeEmbeddings(
        model="text-embedding-v4",
        dashscope_api_key="fake-key",
    )
    # Override instance methods too
    emb_module._embeddings.embed_documents = _fake_embed_documents
    emb_module._embeddings.embed_query = _fake_embed_query

    # Mock LLM (ChatTongyi)
    import app.rag.chain as chain_module
    from unittest.mock import AsyncMock, MagicMock

    async def fake_rag_query(question: str, history_text: str = "") -> tuple[str, list[dict]]:
        """Fake RAG query that returns a plausible response instantly."""
        answer = (
            f"根据知识库信息，关于「{question[:30]}」的问题，"
            f"相关商品信息如下：该商品在我们的知识库中有详细记录 [ref:0]。"
            f"价格和规格参数与知识库中记录一致，建议参考具体商品页面获取最新信息。"
        )
        citations = [{
            "chunk_id": "doc_1_chunk_0",
            "document_name": "products.csv",
            "content_preview": f"相关商品数据...",
            "score": 0.85,
        }]
        return answer, citations

    chain_module.query_rag = fake_rag_query

    print("[mock] DashScope embeddings + LLM calls are now MOCKED")
