"""Application configuration via pydantic-settings."""
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).parent.parent.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # DashScope
    dashscope_api_key: str = "sk-your-api-key-here"
    text_model: str = "qwen-plus"          # 文本问答模型
    vision_model: str = "qwen3-vl-plus"    # 多模态图片问答模型（以 DashScope 控制台可用模型为准）
    llm_temperature: float = 0.3
    embedding_model: str = "text-embedding-v4"

    # JWT
    jwt_secret_key: str = "langchain-rag-jwt-secret-key-2026"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    # App
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    debug: bool = True

    # Paths
    data_dir: Path = Path(__file__).parent.parent.parent / "data"
    upload_dir: Path = Path(__file__).parent.parent.parent / "data" / "uploads"
    chroma_dir: Path = Path(__file__).parent.parent.parent / "data" / "chroma_db"
    export_dir: Path = Path(__file__).parent.parent.parent / "data" / "exports"

    # Database
    @property
    def database_url(self) -> str:
        db_path = self.data_dir / "app.db"
        return f"sqlite+aiosqlite:///{db_path}"

    @property
    def database_url_sync(self) -> str:
        db_path = self.data_dir / "app.db"
        return f"sqlite:///{db_path}"

    # RAG
    chunk_size: int = 100
    chunk_overlap: int = 20
    # 父子 Chunk：child 用于检索/精排，parent 用于喂给 LLM 生成
    parent_chunk_size: int = 400
    parent_chunk_overlap: int = 40
    parent_context_top_k: int = 5  # 最多喂给 LLM 的父块数（按命中顺序去重）
    retrieval_top_k: int = 20  # 每条检索路的候选数（稠密/BM25 各取 top-N 再融合）
    final_top_k: int = 5
    semantic_cache_threshold: float = 0.95
    similarity_threshold: float = 0.5  # 兼容旧逻辑；严格拒答使用 refusal_threshold
    rrf_k: int = 60  # RRF 融合常数：score(doc) = Σ 1/(k + rank)

    # 拒答 / 严格模式
    strict_rag: bool = True            # True: 低相关度直接拒答；False: 回退通用对话
    refusal_threshold: float = 0.5     # rerank 模式用精排分数；回退时用稠密/归一化 RRF 分数
    refusal_message: str = "暂未找到相关信息，建议联系人工客服。"
    content_blocked_message: str = "图片内容不合规，请更换图片后重试。"

    # 安全意图拦截（动作/注入/越权）
    guard_enabled: bool = True
    guard_llm_enabled: bool = False     # 规则未命中且意图模糊时，可选 LLM 分类兜底
    unsafe_intent_message: str = (
        "该请求超出知识问答范围，我无法执行退款、修改订单等操作。"
        "请通过订单页申请或联系人工客服。"
    )

    # 重排序（P1）
    # pilot 对比：qwen3.7-text-rerank 整体 R@5 97.6% / version 87.5%；
    # gte-rerank-v2 为 95.2% / 79.2%，所以默认用前者。
    rerank_enabled: bool = True
    rerank_model: str = "qwen3.7-text-rerank"
    rerank_top_n: int = 20
    rerank_timeout: float = 10.0

    # 服务间鉴权（项目三 Agent 调用 /api/search）
    # 与 Agent 侧 RAG_SERVICE_TOKEN 一致；留空时 /api/search fail-closed 503。
    rag_service_token: str = ""

    # 可观测性 / 评测
    trace_enabled: bool = True
    trace_dir: Path = Path(__file__).parent.parent.parent / "data" / "traces"
    eval_mode: bool = False            # 评测时绕过缓存、temperature=0

    # Admin
    admin_username: str = "admin"
    admin_password: str = "123456"
    admin_email: str = "admin@example.com"


settings = Settings()
