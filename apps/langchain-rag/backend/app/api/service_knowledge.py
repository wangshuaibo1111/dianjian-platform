"""Service-to-service knowledge administration.

Agent 管理后台通过 X-Service-Token 调用这里维护知识库，不暴露 RAG 的
管理员用户名/密码，也不需要把 RAG 引擎代码搬进 Agent 进程。
"""

from __future__ import annotations

import hmac
from datetime import datetime

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models import DocumentStatus, User, UserRole
from app.rag.vector_store import delete_documents
from app.schemas.document import DocumentListResponse, DocumentOut
from app.services.document_service import (
    delete_document,
    get_documents,
    process_document,
    upload_document,
)

router = APIRouter(prefix="/api/service/knowledge", tags=["Service Knowledge"])

ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md", ".csv", ".json", ".docx", ".xlsx"}
MAX_FILE_SIZE = 50 * 1024 * 1024


def require_service_token(request: Request) -> None:
    configured = (settings.rag_service_token or "").strip()
    if not configured:
        raise HTTPException(
            status_code=503, detail="RAG_SERVICE_TOKEN 未配置，知识管理接口不可用"
        )
    provided = request.headers.get("X-Service-Token", "")
    if not provided or not hmac.compare_digest(provided, configured):
        raise HTTPException(status_code=403, detail="服务令牌无效")


def _parse_dt(value: str | None, field: str) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"{field} 格式应为 ISO 8601，例如 2026-07-01T00:00:00",
        ) from exc


async def _admin_user(db: AsyncSession) -> User:
    result = await db.scalars(
        select(User).where(User.role == UserRole.admin).limit(1)
    )
    admin = result.first()
    if admin is None:
        raise HTTPException(status_code=503, detail="RAG 管理员账号不存在")
    return admin


@router.get("/documents", response_model=DocumentListResponse)
async def list_documents(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = Query(None),
    visibility: str | None = Query(None),
    _: None = Depends(require_service_token),
    db: AsyncSession = Depends(get_db),
):
    if visibility not in {None, "", "public", "internal"}:
        raise HTTPException(status_code=400, detail="visibility 只能是 public/internal")
    docs, total = await get_documents(
        db, page, page_size, status, visibility or None
    )
    return DocumentListResponse(
        items=[DocumentOut.model_validate(d) for d in docs],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/documents", response_model=DocumentOut, status_code=201)
async def upload(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    doc_type: str = Form("general"),
    visibility: str = Form("internal"),
    version: str = Form("v1"),
    effective_from: str | None = Form(None),
    effective_to: str | None = Form(None),
    is_active: bool = Form(True),
    _: None = Depends(require_service_token),
    db: AsyncSession = Depends(get_db),
):
    visibility = (visibility or "internal").strip().lower()
    if visibility not in {"public", "internal"}:
        raise HTTPException(status_code=400, detail="visibility 只能是 public/internal")

    filename = file.filename or "unknown"
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件类型: {ext}。支持: {', '.join(ALLOWED_EXTENSIONS)}",
        )
    content = await file.read()
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(status_code=400, detail="文件大小超过限制 (50MB)")
    if len(content) == 0:
        raise HTTPException(status_code=400, detail="文件为空")

    admin = await _admin_user(db)
    doc = await upload_document(
        db,
        filename,
        content,
        admin,
        doc_type=doc_type or "general",
        visibility=visibility,
        version=version or "v1",
        effective_from=_parse_dt(effective_from, "effective_from"),
        effective_to=_parse_dt(effective_to, "effective_to"),
        is_active=is_active,
    )
    await db.commit()

    from app.database import async_session_factory

    async def process():
        async with async_session_factory() as bg_db:
            try:
                await process_document(bg_db, doc.id)
                await bg_db.commit()
            except Exception:
                await bg_db.rollback()

    background_tasks.add_task(process)
    return DocumentOut.model_validate(doc)


@router.delete("/documents/{document_id}")
async def remove(
    document_id: int,
    _: None = Depends(require_service_token),
    db: AsyncSession = Depends(get_db),
):
    await delete_document(db, document_id)
    await db.commit()
    return {"deleted": True, "documentId": document_id}


@router.post("/documents/{document_id}/reindex", response_model=DocumentOut)
async def reindex(
    document_id: int,
    _: None = Depends(require_service_token),
    db: AsyncSession = Depends(get_db),
):
    # 只需要确认文档存在；process_document 会重新解析并写回状态。
    from app.models import Document

    doc_result = await db.scalars(select(Document).where(Document.id == document_id))
    doc = doc_result.first()
    if doc is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    delete_documents(document_id)
    doc.status = DocumentStatus.pending
    doc.error_message = None
    await db.commit()
    await process_document(db, document_id)
    await db.commit()
    await db.refresh(doc)
    return DocumentOut.model_validate(doc)
