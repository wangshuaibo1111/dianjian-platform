"""Document service - upload, parse, chunk, embed pipeline."""
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import Document, DocumentStatus, User
from app.utils.file_parser import parse_file
from app.utils.text_splitter import split_text_parent_child
from app.rag.vector_store import add_documents, delete_documents, get_chunk_count
from app.rag.retriever import invalidate_bm25_cache
from app.rag.versioning import FAR_FUTURE_TS


def _to_ts(value: datetime | None) -> int | None:
    """Convert a naive/aware datetime to a UTC epoch timestamp."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return int(value.timestamp())


async def upload_document(
    db: AsyncSession,
    filename: str,
    file_content: bytes,
    user: User,
    doc_type: str = "general",
    visibility: str = "internal",
    version: str = "v1",
    effective_from: datetime | None = None,
    effective_to: datetime | None = None,
    is_active: bool = True,
) -> Document:
    """Save uploaded file, create DB record, trigger async processing."""
    # Generate unique filename to avoid collisions
    ext = Path(filename).suffix
    unique_name = f"{uuid.uuid4().hex}{ext}"
    file_path = settings.upload_dir / unique_name

    # Save file to disk
    with open(file_path, "wb") as f:
        f.write(file_content)

    file_size = len(file_content)
    file_type = ext.lstrip(".").lower()

    # Create DB record
    doc = Document(
        filename=filename,
        file_type=file_type,
        file_size=file_size,
        file_path=str(file_path),
        status=DocumentStatus.pending,
        doc_type=doc_type,
        visibility=visibility,
        version=version,
        effective_from=effective_from,
        effective_to=effective_to,
        is_active=is_active,
        uploaded_by=user.id,
    )
    db.add(doc)
    await db.flush()
    await db.refresh(doc)
    return doc


async def process_document(db: AsyncSession, document_id: int) -> None:
    """Process a document: parse → chunk → embed. Call this in background."""
    # Fetch document
    stmt = select(Document).where(Document.id == document_id)
    result = await db.scalars(stmt)
    doc = result.first()
    if not doc:
        return

    try:
        # Step 1: Parse
        doc.status = DocumentStatus.parsing
        await db.flush()
        text = parse_file(doc.file_path)

        # Step 2: Chunk
        doc.status = DocumentStatus.embedding
        await db.flush()

        effective_from_ts = _to_ts(doc.effective_from)
        effective_to_ts = _to_ts(doc.effective_to)
        versioned_int = 1 if (doc.effective_from or doc.effective_to) else 0
        metadata_base = {
            "document_id": doc.id,
            "document_name": doc.filename,
            "file_type": doc.file_type,
            "upload_time": doc.created_at.isoformat() if doc.created_at else "",
            "doc_type": doc.doc_type,
            "visibility": doc.visibility,
            "version": doc.version,
            "effective_from_ts": effective_from_ts if effective_from_ts is not None else 0,
            "effective_to_ts": effective_to_ts if effective_to_ts is not None else FAR_FUTURE_TS,
            "is_active_int": 1 if doc.is_active else 0,
            "versioned_int": versioned_int,
        }

        # Child chunks are embedded/indexed; each carries its parent block
        # (`parent_text`) for the generation context.
        chunks = split_text_parent_child(text, metadata_base)

        # Step 3: Embed & Store
        add_documents(chunks)
        invalidate_bm25_cache()  # 新 chunk 入库，BM25 索引下次查询时重建

        # Step 4: Mark as ready
        doc.status = DocumentStatus.ready
        doc.chunk_count = len(chunks)
        await db.flush()

    except Exception as e:
        doc.status = DocumentStatus.failed
        doc.error_message = str(e)
        await db.flush()


async def get_documents(
    db: AsyncSession,
    page: int = 1,
    page_size: int = 20,
    status: str | None = None,
    visibility: str | None = None,
) -> tuple[list[Document], int]:
    """List documents with pagination and optional visibility filter."""
    stmt = select(Document)
    count_stmt = select(func.count(Document.id))

    if status:
        stmt = stmt.where(Document.status == status)
        count_stmt = count_stmt.where(Document.status == status)
    if visibility:
        stmt = stmt.where(Document.visibility == visibility)
        count_stmt = count_stmt.where(Document.visibility == visibility)

    stmt = stmt.order_by(Document.created_at.desc())
    stmt = stmt.offset((page - 1) * page_size).limit(page_size)

    result = await db.scalars(stmt)
    docs = list(result.all())

    total_result = await db.scalars(count_stmt)
    total = total_result.first() or 0

    return docs, total


async def delete_document(db: AsyncSession, document_id: int) -> None:
    """Delete document record, file, and vector data."""
    stmt = select(Document).where(Document.id == document_id)
    result = await db.scalars(stmt)
    doc = result.first()
    if not doc:
        return

    # Delete file
    try:
        os.remove(doc.file_path)
    except OSError:
        pass

    # Delete vectors
    delete_documents(document_id)
    invalidate_bm25_cache()  # chunk 已删除，BM25 索引下次查询时重建

    # Delete DB record
    await db.delete(doc)
    await db.flush()


async def get_stats(db: AsyncSession) -> dict:
    """Get knowledge base statistics."""
    # Document stats
    total_stmt = select(func.count(Document.id))
    total = (await db.scalars(total_stmt)).first() or 0

    ready_stmt = select(func.count(Document.id)).where(Document.status == DocumentStatus.ready)
    ready = (await db.scalars(ready_stmt)).first() or 0

    pending_stmt = select(func.count(Document.id)).where(
        Document.status.in_([DocumentStatus.pending, DocumentStatus.parsing, DocumentStatus.embedding])
    )
    pending = (await db.scalars(pending_stmt)).first() or 0

    failed_stmt = select(func.count(Document.id)).where(Document.status == DocumentStatus.failed)
    failed = (await db.scalars(failed_stmt)).first() or 0

    # Total size
    size_stmt = select(func.coalesce(func.sum(Document.file_size), 0))
    total_size = (await db.scalars(size_stmt)).first() or 0

    # Chunk count from ChromaDB
    total_chunks = get_chunk_count()

    return {
        "total_documents": total,
        "ready_count": ready,
        "pending_count": pending,
        "failed_count": failed,
        "total_size": total_size,
        "total_chunks": total_chunks,
    }
