"""Request-level tracing for the RAG pipeline.

Each request appends one JSON line to data/traces/YYYY-MM-DD.jsonl.
Tracing is best-effort: a write failure must never break the request.
"""
import json
import uuid
from datetime import datetime, timezone

from app.config import settings


def new_trace_id() -> str:
    """Generate a short unique trace id."""
    return uuid.uuid4().hex


def now_iso() -> str:
    """Current UTC time in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def write_trace(trace: dict) -> None:
    """Append a trace record to today's JSONL file (if enabled)."""
    if not settings.trace_enabled:
        return
    try:
        settings.trace_dir.mkdir(parents=True, exist_ok=True)
        path = settings.trace_dir / f"{datetime.now(timezone.utc):%Y-%m-%d}.jsonl"
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(trace, ensure_ascii=False) + "\n")
    except Exception:
        # Observability must never take down the main path.
        pass
