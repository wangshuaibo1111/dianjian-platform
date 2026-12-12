"""Tests for hybrid retriever — RRF fusion, retrieval pipeline, BM25 cache."""
import pytest
from langchain_core.documents import Document

import app.rag.retriever as retriever
from app.rag.retriever import (
    rrf_fusion,
    RRF_K,
    get_bm25_retriever,
    invalidate_bm25_cache,
)


def _doc(content: str, name: str = "d.csv", chunk: str = "c0") -> Document:
    return Document(
        page_content=content,
        metadata={"document_name": name, "chunk_id": chunk},
    )


class TestRRFFusion:
    """Test reciprocal rank fusion scoring."""

    def test_doc_in_both_lists_ranks_first(self):
        """A doc found by both retrievers should outrank single-list docs."""
        dense = [
            ("A", {"chunk_id": "A"}, 0.9),
            ("B", {"chunk_id": "B"}, 0.85),
            ("C", {"chunk_id": "C"}, 0.8),
        ]
        bm25 = [_doc("C", chunk="C")]
        fused = rrf_fusion(dense, bm25)
        assert list(fused.keys())[0] == "C"

    def test_bm25_only_doc_enters_results(self):
        """A BM25-only doc should still enter the fused results."""
        dense = [("A", {"chunk_id": "A"}, 0.9)]
        bm25 = [_doc("X", chunk="X")]
        fused = rrf_fusion(dense, bm25)
        assert "X" in fused
        assert fused["X"] == pytest.approx(1.0 / (RRF_K + 1))

    def test_rank_contribution_decays(self):
        """Higher rank (smaller rank number) contributes more."""
        dense = [
            ("A", {"chunk_id": "A"}, 0.9),
            ("B", {"chunk_id": "B"}, 0.85),
        ]
        fused = rrf_fusion(dense, [])
        assert fused["A"] > fused["B"]

    def test_double_hit_accumulates(self):
        """Rank #1 in both lists accumulates both contributions."""
        dense = [("A", {"chunk_id": "A"}, 0.9)]
        bm25 = [_doc("A", chunk="A")]
        fused = rrf_fusion(dense, bm25)
        assert fused["A"] == pytest.approx(2.0 / (RRF_K + 1))

    def test_same_content_different_chunks_not_merged(self):
        """Identical text in different chunks must not collapse (F1 fix)."""
        dense = [("same text", {"chunk_id": "old"}, 0.9)]
        bm25 = [_doc("same text", chunk="new")]
        fused = rrf_fusion(dense, bm25)
        assert set(fused) == {"old", "new"}

    def test_empty_inputs(self):
        """Empty knowledge base should yield empty fusion."""
        assert rrf_fusion([], []) == {}


class TestRetrieveDocuments:
    """Test the full hybrid retrieval pipeline (mocked search)."""

    def test_fusion_order_and_bm25_metadata(self, monkeypatch):
        """Fused order by RRF; BM25-only docs keep metadata + normalized score."""
        monkeypatch.setattr(
            retriever,
            "search_similar",
            lambda q, top_k=None, apply_threshold=True, where=None: [
                ("A内容", {"document_name": "a.csv", "chunk_id": "cA"}, 0.9),
                ("B内容", {"document_name": "b.csv", "chunk_id": "cB"}, 0.85),
                ("C内容", {"document_name": "c.csv", "chunk_id": "cC"}, 0.8),
            ],
        )

        class FakeBM25:
            def invoke(self, query):
                return [
                    _doc("C内容", "c.csv", "cC"),
                    _doc("X内容", "x.csv", "cX"),
                ]

        monkeypatch.setattr(retriever, "get_bm25_retriever", lambda scope=None, visibility=None: FakeBM25())

        docs = retriever.retrieve_documents("测试", top_k=4)

        # C 双路命中 → 融合分数最高，且保留稠密相似度
        assert docs[0]["content"] == "C内容"
        assert docs[0]["score"] == 0.8
        assert docs[0]["final_score"] == 0.8
        assert docs[0]["metadata"]["document_name"] == "c.csv"
        assert "rrf_score" in docs[0]
        # X 纯 BM25 命中（BM25 第 2 名）→ 归一化相关度 1/62 / (2/61) ≈ 0.49
        # 融合顺序：C > A > B > X（B 与 X 分数相同，B 在稠密循环先插入）
        assert docs[3]["content"] == "X内容"
        assert docs[3]["score"] == pytest.approx(0.49, abs=0.01)
        assert docs[3]["final_score"] == pytest.approx(0.49, abs=0.01)
        assert docs[3]["metadata"]["document_name"] == "x.csv"
        assert docs[3]["bm25_rank"] == 2
        # 截断到 top_k
        assert len(docs) == 4

    def test_dense_mode(self, monkeypatch):
        """Dense-only mode skips BM25 and keeps cosine scores."""
        monkeypatch.setattr(
            retriever,
            "search_similar",
            lambda q, top_k=None, apply_threshold=True, where=None: [
                ("A", {"chunk_id": "A"}, 0.9),
                ("B", {"chunk_id": "B"}, 0.8),
            ],
        )
        docs = retriever.retrieve_documents("测试", top_k=2, mode="dense")
        assert [d["content"] for d in docs] == ["A", "B"]
        assert all(d["bm25_rank"] is None for d in docs)
        assert docs[0]["final_score"] == 0.9

    def test_hybrid_rerank_calls_reranker(self, monkeypatch):
        """hybrid_rerank should build the RRF pool, then rerank to top_k."""
        monkeypatch.setattr(
            retriever,
            "search_similar",
            lambda q, top_k=None, apply_threshold=True, where=None: [
                ("A", {"chunk_id": "A"}, 0.9),
                ("B", {"chunk_id": "B"}, 0.8),
                ("C", {"chunk_id": "C"}, 0.7),
            ],
        )

        class FakeBM25:
            def invoke(self, query):
                return [_doc("C", chunk="C")]

        monkeypatch.setattr(
            retriever, "get_bm25_retriever", lambda scope=None, visibility=None: FakeBM25()
        )
        calls = {}

        def fake_rerank(query, candidates, top_n=None):
            calls["query"] = query
            calls["n"] = len(candidates)
            calls["top_n"] = top_n
            out = []
            for c in candidates[:top_n]:
                item = dict(c)
                item["rerank_score"] = 0.9
                item["final_score"] = 0.9
                item["rerank_fallback"] = False
                out.append(item)
            return out

        monkeypatch.setattr(retriever, "rerank", fake_rerank)
        docs = retriever.retrieve_documents("测试", top_k=2, mode="hybrid_rerank")
        assert calls["top_n"] == 2
        assert calls["n"] >= 2
        assert len(docs) == 2
        assert docs[0]["rerank_score"] == 0.9

    def test_empty_knowledge_base(self, monkeypatch):
        """Empty KB should return empty list, not crash."""
        monkeypatch.setattr(
            retriever,
            "search_similar",
            lambda q, top_k=None, apply_threshold=True, where=None: [],
        )
        monkeypatch.setattr(retriever, "get_bm25_retriever", lambda scope=None, visibility=None: None)
        assert retriever.retrieve_documents("测试") == []


class TestBM25Cache:
    """Test BM25 index caching and invalidation."""

    def test_cache_hit_and_invalidation(self, monkeypatch):
        """Index builds once per cache generation; invalidate triggers rebuild."""
        calls = {"n": 0}

        def fake_build(scope=None, visibility=None):
            calls["n"] += 1
            return "index"

        monkeypatch.setattr(retriever, "build_bm25_retriever", fake_build)
        invalidate_bm25_cache()
        assert get_bm25_retriever() == "index"
        assert get_bm25_retriever() == "index"
        assert calls["n"] == 1  # 第二次命中缓存，不重建

        invalidate_bm25_cache()
        get_bm25_retriever()
        assert calls["n"] == 2  # 失效后重建

        invalidate_bm25_cache()  # 清理全局状态，避免影响其他测试
