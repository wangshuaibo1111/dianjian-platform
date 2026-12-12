"""FastAPI application entry point."""
import os
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware

from app.config import settings
from app.database import init_db, async_session_factory
from app.services.auth_service import create_admin_if_not_exists


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup / shutdown lifecycle."""
    # Startup
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    settings.export_dir.mkdir(parents=True, exist_ok=True)

    await init_db()

    # Ensure admin exists on startup
    async with async_session_factory() as db:
        await create_admin_if_not_exists(db)
        await db.commit()

    # Set DashScope API key env var for LangChain
    os.environ["DASHSCOPE_API_KEY"] = settings.dashscope_api_key

    yield
    # Shutdown


app = FastAPI(
    title="LangChain RAG 企业级知识库问答系统",
    description="基于 LangChain + 通义千问 的电商商品知识库智能问答系统",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS - allow frontend dev server
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Gzip compression
app.add_middleware(GZipMiddleware, minimum_size=1024)

# Rate limiting
from app.middleware.rate_limit import rate_limit_middleware
app.middleware("http")(rate_limit_middleware)

# ── Routes ─────────────────────────────────────────────────────────
from app.api.auth import router as auth_router
from app.api.documents import router as documents_router
from app.api.conversations import router as conversations_router
from app.api.chat import router as chat_router
from app.api.search import router as search_router
from app.api.service_knowledge import router as service_knowledge_router
from app.api.service_vision import router as service_vision_router

app.include_router(auth_router)
app.include_router(documents_router)
app.include_router(conversations_router)
app.include_router(chat_router)
app.include_router(search_router)
app.include_router(service_knowledge_router)
app.include_router(service_vision_router)


@app.get("/", tags=["Health"])
async def root():
    return {
        "message": "LangChain RAG 知识库问答系统",
        "version": "1.0.0",
        "docs": "/docs",
    }
