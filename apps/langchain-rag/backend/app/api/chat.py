"""Chat API routes with SSE streaming."""
import json
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.dependencies import get_current_user
from app.models import User, Conversation, Message
from app.schemas.chat import ChatRequest
from app.rag.chain import query_rag
from app.rag.embeddings import embed_query

router = APIRouter(prefix="/api/chat", tags=["Chat"])


# ── Simple in-memory semantic cache ────────────────────────────────
from cachetools import TTLCache
import numpy as np

semantic_cache: TTLCache = TTLCache(maxsize=500, ttl=3600)  # 1h TTL

def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity between two vectors."""
    a_np = np.array(a)
    b_np = np.array(b)
    return float(np.dot(a_np, b_np) / (np.linalg.norm(a_np) * np.linalg.norm(b_np)))


def check_semantic_cache(query: str) -> tuple[str, list[dict]] | None:
    """Check if a semantically similar query is in cache (cosine > 0.95)."""
    try:
        query_emb = embed_query(query)
        best_match = None
        best_similarity = 0
        for cached_emb, cached_result in semantic_cache.items():
            sim = cosine_similarity(query_emb, cached_emb)
            if sim > best_similarity:
                best_similarity = sim
                best_match = cached_result
        if best_similarity >= settings.semantic_cache_threshold and best_match:
            return best_match
    except Exception:
        pass
    return None


def set_semantic_cache(query: str, result: tuple[str, list[dict]]):
    """Store query result in semantic cache."""
    try:
        query_emb = embed_query(query)
        # Use tuple as key (hashable)
        semantic_cache[tuple(query_emb)] = result
    except Exception:
        pass


# ── Routes ─────────────────────────────────────────────────────────

@router.post("/{conversation_id}")
async def chat(
    conversation_id: int,
    request: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Send a message and get a streaming RAG response via SSE."""
    # Verify ownership
    conv_stmt = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.user_id == current_user.id,
    )
    conv_result = await db.scalars(conv_stmt)
    conversation = conv_result.first()
    if not conversation:
        raise HTTPException(status_code=404, detail="会话不存在")

    # Save user message
    user_msg = Message(
        conversation_id=conversation_id,
        role="user",
        content=request.message,
    )
    db.add(user_msg)
    await db.flush()

    # Build conversation history
    history_stmt = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.desc())
        .limit(20)  # Last 10 rounds
    )
    history_result = await db.scalars(history_stmt)
    history_msgs = list(history_result.all())
    history_msgs.reverse()

    history_text = ""
    for msg in history_msgs[:-1]:  # exclude the just-created user message
        role = "用户" if msg.role == "user" else "助手"
        history_text += f"{role}: {msg.content}\n"

    # Check semantic cache (text-only, skip if images attached)
    cached = None if request.images else check_semantic_cache(request.message)

    # Auto-generate title for new conversations
    if conversation.title == "新对话" or not conversation.title.strip():
        conversation.title = request.message[:50]
        await db.flush()

    await db.commit()

    async def event_stream():
        if cached:
            answer, citations = cached
            # Save assistant message
            async with async_session_factory() as bg_db:
                try:
                    assistant_msg = Message(
                        conversation_id=conversation_id,
                        role="assistant",
                        content=answer,
                        citations=citations,
                        is_rejected=False,
                        blocked=False,
                        unsafe=False,
                        latency_ms=0,
                        token_usage={},
                    )
                    bg_db.add(assistant_msg)
                    await bg_db.commit()
                except Exception:
                    await bg_db.rollback()

            # Send cached result as single SSE event
            yield f"data: {json.dumps({'type': 'token', 'content': answer}, ensure_ascii=False)}\n\n"
            yield f"data: {json.dumps({'type': 'citations', 'citations': citations}, ensure_ascii=False)}\n\n"
            yield f"data: {json.dumps({'type': 'meta', 'rejected': False, 'blocked': False, 'unsafe': False, 'reason': 'cached', 'latency_ms': 0, 'token_usage': {}}, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"
            return

        # Real-time RAG
        try:
            result = await query_rag(request.message, history_text, images=request.images)
            latency_ms = (result.trace.get("latency_ms") or {}).get("total")
            token_usage = result.trace.get("token_usage")

            # Save assistant message
            from app.database import async_session_factory as asf
            async with asf() as bg_db:
                try:
                    assistant_msg = Message(
                        conversation_id=conversation_id,
                        role="assistant",
                        content=result.answer,
                        citations=result.citations,
                        is_rejected=result.rejected,
                        blocked=result.blocked,
                        unsafe=result.unsafe,
                        latency_ms=latency_ms,
                        token_usage=token_usage,
                    )
                    bg_db.add(assistant_msg)
                    await bg_db.commit()
                except Exception:
                    await bg_db.rollback()

            # Send the full answer as a single token event
            yield f"data: {json.dumps({'type': 'token', 'content': result.answer}, ensure_ascii=False)}\n\n"
            yield f"data: {json.dumps({'type': 'citations', 'citations': result.citations}, ensure_ascii=False)}\n\n"
            yield f"data: {json.dumps({'type': 'meta', 'rejected': result.rejected, 'blocked': result.blocked, 'unsafe': result.unsafe, 'reason': result.reason, 'latency_ms': latency_ms, 'token_usage': token_usage}, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"

            # Cache only grounded answers; refusals/blocked content may become
            # valid after a KB update or a different image.
            if not result.rejected and not result.blocked:
                set_semantic_cache(request.message, (result.answer, result.citations))

        except Exception as e:
            error_msg = f"抱歉，生成回答时出错：{str(e)}"
            yield f"data: {json.dumps({'type': 'token', 'content': error_msg}, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# Import at bottom to avoid circular import
from app.database import async_session_factory
