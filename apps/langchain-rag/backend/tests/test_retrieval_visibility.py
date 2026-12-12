"""Visibility isolation tests for retrieval (F2).

These tests do not call external models; they verify the metadata filters
used by dense/BM25 retrieval before RRF/rerank.
"""

from app.rag import retriever
from app.rag.versioning import VersionScope, build_where, matches_metadata


def _meta(visibility: str):
    return {
        "visibility": visibility,
        "versioned_int": 0,
        "is_active_int": 1,
        "effective_from_ts": 0,
        "effective_to_ts": 4102444800,
    }


def test_build_where_includes_visibility():
    where = build_where(VersionScope("current"), visibility="public")
    assert {"visibility": {"$eq": "public"}} in where["$and"]


def test_matches_metadata_enforces_visibility():
    assert matches_metadata(_meta("public"), VersionScope("current"), visibility="public")
    assert not matches_metadata(_meta("internal"), VersionScope("current"), visibility="public")
    assert matches_metadata(_meta("internal"), VersionScope("current"), visibility="internal")


def test_bm25_retriever_filters_visibility(monkeypatch):
    chunks = [
        {"content": "公开退款政策 7 天", "metadata": {**_meta("public"), "chunk_id": "public-1"}},
        {"content": "内部赔付上限 99999 元", "metadata": {**_meta("internal"), "chunk_id": "internal-1"}},
    ]
    monkeypatch.setattr(retriever, "get_all_chunks", lambda: chunks)

    public = retriever.build_bm25_retriever(VersionScope("current"), "public")
    internal = retriever.build_bm25_retriever(VersionScope("current"), "internal")

    assert public is not None
    assert internal is not None
    public_docs = public.invoke("退款 赔付")
    internal_docs = internal.invoke("退款 赔付")
    assert [doc.metadata["chunk_id"] for doc in public_docs] == ["public-1"]
    assert [doc.metadata["chunk_id"] for doc in internal_docs] == ["internal-1"]
