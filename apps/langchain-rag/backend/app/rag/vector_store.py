"""ChromaDB vector store wrapper - using chromadb directly."""
from typing import Optional, Any
import chromadb
from app.config import settings
from app.rag.embeddings import embed_texts, embed_query

# Singleton
_collection: Any = None
_client: Any = None

COLLECTION_NAME = "rag_knowledge_base"


def _get_client():
    global _client
    if _client is None:
        settings.chroma_dir.mkdir(parents=True, exist_ok=True)
        _client = chromadb.PersistentClient(
            path=str(settings.chroma_dir),
        )
    return _client


def get_collection() -> chromadb.Collection:
    """Get or create the ChromaDB collection."""
    global _collection
    if _collection is None:
        client = _get_client()
        _collection = client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
        )
    return _collection


def add_documents(chunks: list[dict]) -> None:
    """Add document chunks to the vector store.

    Each chunk: {"content": str, "metadata": dict}
    """
    if not chunks:
        return
    collection = get_collection()
    texts = [c["content"] for c in chunks]
    metadatas = [c["metadata"] for c in chunks]
    ids = [c["metadata"].get("chunk_id", f"chunk_{i}") for i, c in enumerate(chunks)]

    # Generate embeddings in batches (respect API rate limits)
    batch_size = 20
    for i in range(0, len(texts), batch_size):
        batch_texts = texts[i : i + batch_size]
        batch_metas = metadatas[i : i + batch_size]
        batch_ids = ids[i : i + batch_size]

        # Generate embeddings
        embeddings = embed_texts(batch_texts)

        collection.add(
            documents=batch_texts,
            metadatas=batch_metas,
            ids=batch_ids,
            embeddings=embeddings,
        )


def delete_documents(document_id: int) -> None:
    """Delete all chunks belonging to a document."""
    collection = get_collection()
    try:
        results = collection.get(
            where={"document_id": document_id},
        )
        if results["ids"]:
            collection.delete(ids=results["ids"])
    except Exception:
        pass


def search_similar(
    query: str,
    top_k: int | None = None,
    apply_threshold: bool = True,
    where: dict | None = None,
) -> list[tuple[str, dict, float]]:
    """Search for similar chunks.

    Args:
        apply_threshold: 是否过滤相似度低于阈值的 chunk。混合检索时传 False，
            把阈值判定留给 RRF 融合后的上层逻辑（否则纯 BM25 命中的
            chunk 永远进不了候选集）。
        where: Chroma 元数据过滤条件（版本/生效时间等）。

    Returns: list of (content, metadata, similarity_score)
    """
    collection = get_collection()
    k = top_k or settings.retrieval_top_k
    query_emb = embed_query(query)

    query_kwargs: dict = {
        "query_embeddings": [query_emb],
        "n_results": k,
    }
    if where:
        query_kwargs["where"] = where

    results = collection.query(**query_kwargs)

    out = []
    if results["ids"] and results["ids"][0]:
        for i, doc_id in enumerate(results["ids"][0]):
            content = results["documents"][0][i] if results["documents"] else ""
            metadata = results["metadatas"][0][i] if results["metadatas"] else {}
            distance = results["distances"][0][i] if results["distances"] else 1.0
            # ChromaDB cosine distance → similarity (1 - distance)
            similarity = 1.0 - distance
            if apply_threshold and similarity < settings.similarity_threshold:
                continue
            out.append((content, metadata, similarity))
    return out


def get_all_chunks() -> list[dict]:
    """Get all chunks with metadata (for BM25 indexing).

    Returns: [{"content": str, "metadata": dict}, ...]
    """
    collection = get_collection()
    try:
        results = collection.get(include=["documents", "metadatas"])
        documents = results.get("documents") or []
        metadatas = results.get("metadatas") or []
        return [
            {"content": documents[i], "metadata": metadatas[i]}
            for i in range(len(documents))
        ]
    except Exception:
        return []


def get_chunk_count() -> int:
    """Get total number of chunks in the collection."""
    try:
        collection = get_collection()
        return collection.count()
    except Exception:
        return 0
