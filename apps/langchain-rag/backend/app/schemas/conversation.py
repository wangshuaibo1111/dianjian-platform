"""Conversation schemas."""
from datetime import datetime
from pydantic import BaseModel, Field


class ConversationCreate(BaseModel):
    title: str = Field(default="新对话", max_length=200)


class ConversationUpdate(BaseModel):
    title: str = Field(max_length=200)


class ConversationOut(BaseModel):
    id: int
    user_id: int
    title: str
    message_count: int = 0
    last_message_preview: str | None = None
    created_at: datetime
    updated_at: datetime


class MessageOut(BaseModel):
    id: int
    conversation_id: int
    role: str
    content: str
    citations: list[dict] | None = None
    is_rejected: bool = False
    blocked: bool = False
    unsafe: bool = False
    latency_ms: int | None = None
    token_usage: dict | None = None
    created_at: datetime

    model_config = {"from_attributes": True}
