"""Documents API routes (admin only)."""
from datetime import datetime

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_admin_user
from app.models import User
from app.schemas.document import DocumentOut, DocumentListResponse, DocumentStats
from app.services.document_service import (
    upload_document,
    process_document,
    get_documents,
    delete_document,
    get_stats,
)

router = APIRouter(prefix="/api/documents", tags=["Documents"])

ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md", ".csv", ".json", ".docx", ".xlsx"}
MAX_FILE_SIZE = 50 * 1024 * 1024  # 50MB


def _parse_dt(value: str | None, field: str) -> datetime | None:
    """Parse an ISO-8601 datetime form field."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"{field} 格式应为 ISO 8601，例如 2026-07-01T00:00:00",
        )


@router.get("", response_model=DocumentListResponse)
async def list_documents(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str | None = Query(None),
    current_user: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    docs, total = await get_documents(db, page, page_size, status)
    return DocumentListResponse(
        items=[DocumentOut.model_validate(d) for d in docs],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/upload", response_model=DocumentOut)
async def upload(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    doc_type: str = Form("general"),
    visibility: str = Form("internal"),
    version: str = Form("v1"),
    effective_from: str | None = Form(None),
    effective_to: str | None = Form(None),
    is_active: bool = Form(True),
    current_user: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    visibility = (visibility or "internal").strip().lower()
    if visibility not in {"public", "internal"}:
        raise HTTPException(
            status_code=400,
            detail="visibility 只能是 public 或 internal",
        )

    # Validate extension
    filename = file.filename or "unknown"
    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件类型: {ext}。支持: {', '.join(ALLOWED_EXTENSIONS)}",
        )

    # Read file content
    content = await file.read()
    if len(content) > MAX_FILE_SIZE:
        raise HTTPException(status_code=400, detail="文件大小超过限制 (50MB)")

    if len(content) == 0:
        raise HTTPException(status_code=400, detail="文件为空")

    # Create DB record
    doc = await upload_document(
        db,
        filename,
        content,
        current_user,
        doc_type=doc_type or "general",
        visibility=visibility,
        version=version or "v1",
        effective_from=_parse_dt(effective_from, "effective_from"),
        effective_to=_parse_dt(effective_to, "effective_to"),
        is_active=is_active,
    )
    await db.commit()

    # Process in background with its own session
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


@router.delete("/{document_id}")
async def remove(
    document_id: int,
    current_user: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    await delete_document(db, document_id)
    await db.commit()
    return {"message": "文档已删除"}


@router.get("/stats", response_model=DocumentStats)
async def document_stats(
    current_user: User = Depends(get_admin_user),
    db: AsyncSession = Depends(get_db),
):
    stats = await get_stats(db)
    return DocumentStats(**stats)
