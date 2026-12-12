"""Text splitters: flat chunks and parent-child chunks.

Parent-child chunking separates the retrieval unit from the generation unit:
- child (~100 chars) is embedded / BM25-indexed / reranked for precise hits;
- parent (~400 chars) is what the LLM reads, so evidence is not cut at a
  chunk boundary.

The flat `split_text` path is kept for compatibility with existing callers.
"""
import re

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.config import settings


# Zero-width split before a Markdown heading, keeping the heading with its
# section instead of orphaning it at the end of the previous block.
_MARKDOWN_HEADING_RE = re.compile(r"(?m)(?=^#{1,6}\s)")


def create_splitter(
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> RecursiveCharacterTextSplitter:
    """Create a recursive splitter (defaults to child chunk settings)."""
    return RecursiveCharacterTextSplitter(
        chunk_size=chunk_size or settings.chunk_size,
        chunk_overlap=(
            chunk_overlap if chunk_overlap is not None else settings.chunk_overlap
        ),
        separators=["\n\n", "\n", "。", "！", "？", "；", ".", "!", "?", ";", " ", ""],
        keep_separator=False,
    )


def split_text(text: str, metadata: dict | None = None) -> list[dict]:
    """Split text into flat chunks (legacy path, kept for compatibility)."""
    splitter = create_splitter()
    docs = splitter.create_documents([text], metadatas=[metadata] if metadata else None)
    return [
        {"content": doc.page_content, "metadata": doc.metadata}
        for doc in docs
    ]


def split_markdown_sections(text: str) -> list[str]:
    """Split a document before each Markdown heading."""
    if not text.strip():
        return []
    return [part.strip() for part in _MARKDOWN_HEADING_RE.split(text) if part.strip()]


def split_into_parents(text: str) -> list[str]:
    """Pack Markdown sections into parent blocks.

    A parent never starts in the middle of a section. Sections that alone
    exceed `parent_chunk_size` fall back to recursive splitting with
    `parent_chunk_overlap`; packed sections need no overlap because they are
    complete units.
    """
    text = text.strip()
    if not text:
        return []

    parents: list[str] = []
    buffer = ""
    oversized_splitter = create_splitter(
        chunk_size=settings.parent_chunk_size,
        chunk_overlap=settings.parent_chunk_overlap,
    )

    for section in split_markdown_sections(text):
        if len(section) > settings.parent_chunk_size:
            if buffer:
                parents.append(buffer)
                buffer = ""
            parents.extend(oversized_splitter.split_text(section))
        elif buffer and len(buffer) + len(section) + 2 > settings.parent_chunk_size:
            parents.append(buffer)
            buffer = section
        else:
            buffer = f"{buffer}\n\n{section}" if buffer else section

    if buffer:
        parents.append(buffer)
    return parents


def split_text_parent_child(
    text: str,
    metadata: dict | None = None,
) -> list[dict]:
    """Split text into parent blocks and retrieval-sized child chunks.

    Each child metadata carries `parent_chunk_id`, `parent_index`,
    `parent_text` and `child_index`; `chunk_id` and a document-wide
    `chunk_index` are assigned here so ingestion only adds version metadata.
    """
    metadata = dict(metadata or {})
    doc_key = metadata.get("document_id") or metadata.get("doc_id") or "unknown"
    child_splitter = create_splitter()
    chunks: list[dict] = []
    chunk_index = 0

    for parent_index, parent_text in enumerate(split_into_parents(text)):
        parent_id = f"doc_{doc_key}_parent_{parent_index}"
        # Short parents (most policy docs) yield exactly one child.
        children = child_splitter.split_text(parent_text) or [parent_text]
        for child_index, child_text in enumerate(children):
            meta = dict(metadata)
            meta["parent_chunk_id"] = parent_id
            meta["parent_index"] = parent_index
            meta["parent_text"] = parent_text
            meta["child_index"] = child_index
            meta["chunk_id"] = f"{parent_id}_child_{child_index}"
            meta["chunk_index"] = chunk_index
            chunks.append({"content": child_text, "metadata": meta})
            chunk_index += 1

    return chunks
