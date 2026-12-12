"""Embeddings factory using DashScope (Tongyi embeddings).

Set MOCK_LLM=true to use fake embeddings for stress testing.
"""
import os
import hashlib
import random
from langchain_community.embeddings import DashScopeEmbeddings
from app.config import settings

# Singleton embedding instance
_embeddings: DashScopeEmbeddings | None = None

# Embedding dimension for text-embedding-v4
EMBEDDING_DIM = 1024


def _fake_embedding(text: str) -> list[float]:
    """Generate a deterministic-but-fake embedding (no API call)."""
    seed = int(hashlib.md5(text.encode()).hexdigest()[:8], 16)
    rng = random.Random(seed)
    return [rng.uniform(-1, 1) for _ in range(EMBEDDING_DIM)]


def get_embeddings() -> DashScopeEmbeddings:
    """Get or create the DashScope embeddings instance."""
    global _embeddings
    if _embeddings is None:
        _embeddings = DashScopeEmbeddings(
            model=settings.embedding_model,
            dashscope_api_key=settings.dashscope_api_key,
        )
    return _embeddings


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Generate embeddings for a list of texts."""
    if os.environ.get("MOCK_LLM", "").lower() in ("true", "1", "yes"):
        return [_fake_embedding(t) for t in texts]
    emb = get_embeddings()
    return emb.embed_documents(texts)


def embed_query(text: str) -> list[float]:
    """Generate embedding for a single query."""
    if os.environ.get("MOCK_LLM", "").lower() in ("true", "1", "yes"):
        return _fake_embedding(text)
    emb = get_embeddings()
    return emb.embed_query(text)
