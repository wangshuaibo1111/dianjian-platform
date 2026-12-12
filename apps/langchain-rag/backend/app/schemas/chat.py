"""Chat schemas."""
from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=5000)
    images: list[str] = []  # base64 encoded images (optional)


class ChatCitation(BaseModel):
    chunk_id: str
    document_id: int | None = None
    chunk_index: int | None = None
    document_name: str
    version: str | None = None
    parent_chunk_id: str | None = None
    content_preview: str
    score: float


class ChatResponse(BaseModel):
    conversation_id: int
    message_id: int
    content: str
    citations: list[ChatCitation] = []
    is_rejected: bool = False
    reason: str = "ok"


class FeedbackRequest(BaseModel):
    message_id: int
    rating: str  # "helpful" | "not_helpful"
