"""Conversation API routes."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, delete as sqla_delete
from app.database import get_db
from app.dependencies import get_current_user
from app.models import User, Conversation, Message
from app.schemas.conversation import (
    ConversationCreate, ConversationUpdate, ConversationOut, MessageOut,
)

router = APIRouter(prefix="/api/conversations", tags=["Conversations"])


@router.get("", response_model=list[ConversationOut])
async def list_conversations(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all conversations for the current user."""
    # Get conversations with message count and last message preview
    stmt = (
        select(Conversation)
        .where(Conversation.user_id == current_user.id)
        .order_by(Conversation.updated_at.desc())
    )
    result = await db.scalars(stmt)
    convos = list(result.all())

    out = []
    for c in convos:
        # Count messages
        count_stmt = select(func.count(Message.id)).where(Message.conversation_id == c.id)
        count = (await db.scalars(count_stmt)).first() or 0

        # Last message preview
        last_stmt = (
            select(Message)
            .where(Message.conversation_id == c.id)
            .order_by(Message.created_at.desc())
            .limit(1)
        )
        last_result = await db.scalars(last_stmt)
        last_msg = last_result.first()

        out.append(ConversationOut(
            id=c.id,
            user_id=c.user_id,
            title=c.title,
            message_count=count,
            last_message_preview=last_msg.content[:100] if last_msg else None,
            created_at=c.created_at,
            updated_at=c.updated_at,
        ))
    return out


@router.post("", response_model=ConversationOut, status_code=201)
async def create_conversation(
    data: ConversationCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new conversation."""
    convo = Conversation(user_id=current_user.id, title=data.title)
    db.add(convo)
    await db.flush()
    await db.refresh(convo)
    return ConversationOut(
        id=convo.id,
        user_id=convo.user_id,
        title=convo.title,
        message_count=0,
        last_message_preview=None,
        created_at=convo.created_at,
        updated_at=convo.updated_at,
    )


@router.put("/{conversation_id}")
async def update_conversation(
    conversation_id: int,
    data: ConversationUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Rename a conversation."""
    stmt = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.user_id == current_user.id,
    )
    result = await db.scalars(stmt)
    convo = result.first()
    if not convo:
        raise HTTPException(status_code=404, detail="会话不存在")
    convo.title = data.title
    await db.flush()
    return {"message": "已重命名"}


@router.delete("/{conversation_id}")
async def remove_conversation(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a conversation and all its messages."""
    stmt = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.user_id == current_user.id,
    )
    result = await db.scalars(stmt)
    convo = result.first()
    if not convo:
        raise HTTPException(status_code=404, detail="会话不存在")
    await db.delete(convo)
    await db.flush()
    return {"message": "会话已删除"}


@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
async def get_messages(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get all messages for a conversation."""
    # Verify ownership
    conv_stmt = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.user_id == current_user.id,
    )
    conv_result = await db.scalars(conv_stmt)
    if not conv_result.first():
        raise HTTPException(status_code=404, detail="会话不存在")

    msg_stmt = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at)
    )
    msg_result = await db.scalars(msg_stmt)
    messages = list(msg_result.all())
    return [MessageOut.model_validate(m) for m in messages]
