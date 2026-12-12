"""Tests for text splitter utility."""
import pytest


class TestTextSplitter:
    """Test text chunk splitting."""

    def test_split_short_text(self):
        """Short text under chunk_size should return one chunk."""
        from app.utils.text_splitter import split_text
        chunks = split_text("Hello world", {"doc_id": 1})
        assert len(chunks) == 1
        assert chunks[0]["content"] == "Hello world"
        assert chunks[0]["metadata"]["doc_id"] == 1

    def test_split_long_text(self):
        """Long text should be split into multiple chunks."""
        from app.utils.text_splitter import split_text
        # Generate text longer than chunk_size (500)
        long_text = "这是一段很长的文本。" * 200
        chunks = split_text(long_text, {"doc": "test"})
        assert len(chunks) > 1

    def test_chunks_preserve_content(self):
        """All original content should be present across chunks."""
        from app.utils.text_splitter import split_text
        text = "第一段内容。\n\n第二段内容。\n\n第三段内容。"
        chunks = split_text(text)
        combined = "".join(c["content"] for c in chunks)
        # All non-whitespace characters should be preserved
        assert "第一段内容" in combined
        assert "第二段内容" in combined
        assert "第三段内容" in combined

    def test_metadata_in_all_chunks(self):
        """Every chunk should have the metadata."""
        from app.utils.text_splitter import split_text
        text = "A" * 1000  # Will be split into multiple chunks
        meta = {"source": "test.pdf", "page": 3}
        chunks = split_text(text, meta)
        for chunk in chunks:
            assert "source" in chunk["metadata"]
            assert "content" in chunk
            assert chunk["metadata"]["source"] == "test.pdf"

    def test_empty_text(self):
        """Empty text should return no chunks."""
        from app.utils.text_splitter import split_text
        chunks = split_text("")
        assert len(chunks) == 0

    def test_whitespace_only_text(self):
        """Whitespace-only text should be handled gracefully."""
        from app.utils.text_splitter import split_text
        chunks = split_text("   \n\n   ")
        # Should produce minimal chunks (or empty)
        assert len(chunks) >= 0

    def test_chinese_text_splitting(self):
        """Chinese text should be split on Chinese punctuation."""
        from app.utils.text_splitter import split_text
        text = "第一句话。第二句话！第三句话？第四句话。"
        chunks = split_text(text)
        # Short enough to be one chunk
        assert "第一句话" in chunks[0]["content"]

    def test_ecommerce_product_text(self):
        """E-commerce product data should be splittable."""
        from app.utils.text_splitter import split_text
        products_text = "\n\n".join([
            f"商品{i}：名称Product{i}，价格{i*100}元，规格：标准版"
            for i in range(1, 100)
        ])
        chunks = split_text(products_text)
        assert len(chunks) > 1
        # Product data should be present in chunks
        combined = " ".join(c["content"] for c in chunks)
        assert "商品1" in combined
        assert "商品99" in combined

    def test_splitter_is_reproducible(self):
        """Same input should produce same output."""
        from app.utils.text_splitter import split_text
        text = "A" * 800
        chunks1 = split_text(text)
        chunks2 = split_text(text)
        assert len(chunks1) == len(chunks2)
        for c1, c2 in zip(chunks1, chunks2):
            assert c1["content"] == c2["content"]


class TestParentChildSplitter:
    """Test parent-child chunking used by the ingestion pipeline."""

    def test_short_document_has_single_parent(self):
        """A policy doc under parent_chunk_size becomes one complete parent."""
        from app.utils.text_splitter import split_text_parent_child
        text = (
            "# 退款政策\n\n15 天内可申请退款。\n\n"
            "退款审核通过后 1-3 个工作日到账。"
        )
        chunks = split_text_parent_child(text, {"document_id": 7})

        assert chunks
        assert {c["metadata"]["parent_chunk_id"] for c in chunks} == {
            "doc_7_parent_0"
        }
        for chunk in chunks:
            meta = chunk["metadata"]
            assert meta["parent_text"].startswith("# 退款政策")
            assert chunk["content"] in meta["parent_text"]
            assert meta["chunk_id"].startswith("doc_7_parent_0_child_")

    def test_markdown_sections_split_into_parents(self):
        """Sections are packed by heading and never split mid-section."""
        from app.utils.text_splitter import split_into_parents
        section_a = "# 退款时效\n" + "甲" * 250
        section_b = "# 运费规则\n" + "乙" * 250

        parents = split_into_parents(f"{section_a}\n\n{section_b}")

        assert len(parents) == 2
        assert parents[0].startswith("# 退款时效")
        assert parents[1].startswith("# 运费规则")

    def test_long_section_falls_back_to_recursive_split(self):
        """An oversized section is split and each parent respects the limit."""
        from app.config import settings
        from app.utils.text_splitter import split_into_parents
        text = "# 长政策\n" + "退款规则说明。" * 120

        parents = split_into_parents(text)

        assert len(parents) > 1
        assert all(len(parent) <= settings.parent_chunk_size for parent in parents)

    def test_children_are_retrieval_sized(self):
        """Children stay at chunk_size; parents stay at parent_chunk_size."""
        from app.config import settings
        from app.utils.text_splitter import split_text_parent_child
        chunks = split_text_parent_child(
            "# 长文\n" + "售后政策说明。" * 100,
            {"document_id": 1, "version": "v2"},
        )

        assert len({c["metadata"]["parent_chunk_id"] for c in chunks}) > 1
        for chunk in chunks:
            assert len(chunk["content"]) <= settings.chunk_size
            assert len(chunk["metadata"]["parent_text"]) <= settings.parent_chunk_size
            assert chunk["metadata"]["version"] == "v2"

    def test_chunk_index_is_document_wide(self):
        """chunk_index is unique and contiguous across all parents."""
        from app.utils.text_splitter import split_text_parent_child
        chunks = split_text_parent_child(
            "# A\n" + "甲" * 300 + "\n\n# B\n" + "乙" * 300,
            {"document_id": 2},
        )

        indices = [c["metadata"]["chunk_index"] for c in chunks]
        assert indices == list(range(len(chunks)))

    def test_empty_text_returns_no_chunks(self):
        from app.utils.text_splitter import split_text_parent_child
        assert split_text_parent_child("", {"document_id": 1}) == []
        assert split_text_parent_child("   \n\n  ", {"document_id": 1}) == []
