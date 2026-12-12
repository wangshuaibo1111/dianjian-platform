"""Document schemas."""
from datetime import datetime
from pydantic import BaseModel, Field


class DocumentOut(BaseModel):
    id: int
    filename: str
    file_type: str
    file_size: int
    status: str
    chunk_count: int
    error_message: str | None = None
    doc_type: str = "general"
    visibility: str = "internal"
    version: str = "v1"
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    is_active: bool = True
    uploaded_by: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DocumentListResponse(BaseModel):
    items: list[DocumentOut]
    total: int
    page: int
    page_size: int


class DocumentStats(BaseModel):
    total_documents: int
    total_chunks: int
    total_size: int
    ready_count: int
    pending_count: int
    failed_count: int
