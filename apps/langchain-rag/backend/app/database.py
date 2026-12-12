"""SQLAlchemy async engine and session management."""
import asyncio
import random
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy import event
from sqlalchemy.exc import OperationalError
from app.config import settings

engine = create_async_engine(
    settings.database_url,
    echo=settings.debug,
    connect_args={"check_same_thread": False},  # SQLite specific
    pool_pre_ping=True,    # verify connection is alive before use
)


# ── SQLite Performance: WAL mode + write patience ─────────────

@event.listens_for(engine.sync_engine, "connect")
def set_sqlite_pragma(dbapi_connection, connection_record):
    """Enable WAL mode for concurrent reads during writes."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")       # Write-Ahead Logging — read concurrency
    cursor.execute("PRAGMA busy_timeout=15000")      # Wait 15s instead of immediate lock error
    cursor.execute("PRAGMA synchronous=NORMAL")      # Faster writes (still safe with WAL)
    cursor.execute("PRAGMA cache_size=-8000")        # 8 MB cache
    cursor.execute("PRAGMA foreign_keys=ON")         # Enforce foreign keys
    cursor.close()


async_session_factory = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    pass


# ── Write retry: handles "database is locked" under concurrency ──

MAX_WRITE_RETRIES = 3
RETRY_BASE_DELAY = 0.05   # 50ms
RETRY_MAX_DELAY = 0.3     # 300ms


async def get_db() -> AsyncSession:
    """FastAPI dependency: yield an async DB session.

    Retries on SQLite lock errors (up to 3 times with jitter).
    """
    last_error = None
    for attempt in range(MAX_WRITE_RETRIES):
        async with async_session_factory() as session:
            try:
                yield session
                await session.commit()
                return  # success — exit the retry loop
            except OperationalError as e:
                await session.rollback()
                last_error = e
                if "database is locked" in str(e).lower() and attempt < MAX_WRITE_RETRIES - 1:
                    delay = RETRY_BASE_DELAY + random.uniform(0, RETRY_MAX_DELAY)
                    await asyncio.sleep(delay)
                    continue
                raise
            except Exception:
                await session.rollback()
                raise

    # All retries exhausted
    if last_error:
        raise last_error


# Columns added after the initial schema. create_all() does not alter
# existing SQLite tables, so apply lightweight migrations on startup.
_SCHEMA_MIGRATIONS: dict[str, dict[str, str]] = {
    "messages": {
        "is_rejected": "BOOLEAN NOT NULL DEFAULT 0",
        "blocked": "BOOLEAN NOT NULL DEFAULT 0",
        "unsafe": "BOOLEAN NOT NULL DEFAULT 0",
        "latency_ms": "INTEGER",
        "token_usage": "JSON",
    },
    "documents": {
        "doc_type": "VARCHAR(50) NOT NULL DEFAULT 'general'",
        "visibility": "VARCHAR(20) NOT NULL DEFAULT 'internal'",
        "version": "VARCHAR(50) NOT NULL DEFAULT 'v1'",
        "effective_from": "DATETIME",
        "effective_to": "DATETIME",
        "is_active": "BOOLEAN NOT NULL DEFAULT 1",
    },
}


async def migrate_db() -> None:
    """Add missing columns without dropping existing data."""
    async with engine.begin() as conn:
        for table, columns in _SCHEMA_MIGRATIONS.items():
            result = await conn.exec_driver_sql(f"PRAGMA table_info({table})")
            existing = {row[1] for row in result.fetchall()}
            for name, ddl in columns.items():
                if name not in existing:
                    await conn.exec_driver_sql(
                        f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"
                    )


async def init_db():
    """Create all tables on startup and apply lightweight migrations."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await migrate_db()
