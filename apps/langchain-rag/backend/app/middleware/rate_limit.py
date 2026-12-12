"""
In-memory sliding window rate limiter.

Limits:
- Login/Register: 10 req/min per IP
- Chat/Upload:   30 req/min per user
- General:       60 req/min per IP
"""

import time
from collections import defaultdict
from fastapi import Request, HTTPException, status


# ── Storage: { key: [timestamps] } ───────────────────────────────
_window: dict[str, list[float]] = defaultdict(list)

# ── Limits ───────────────────────────────────────────────────────
LIMITS: dict[str, tuple[int, float]] = {
    # path_pattern: (max_requests, window_seconds)
    "/api/auth/login":    (10, 60),   # 10 login/min
    "/api/auth/register": (5,  60),   # 5 registrations/min
    "/api/auth/":         (20, 60),   # other auth: 20/min
    "/api/chat/":         (30, 60),   # 30 chat queries/min
    "/api/search":        (120, 60),  # Agent 批量检索：120/min
    "/api/documents/upload": (10, 60),  # 10 uploads/min
    "/api/documents/":    (30, 60),   # other doc ops: 30/min
}


def _get_key(request: Request) -> str:
    """Build a rate-limit key: prefix + client identifier."""
    path = request.url.path

    # For authenticated routes, use user_id; otherwise use IP
    user_id = getattr(request.state, "user_id", None)
    if user_id:
        return f"user_{user_id}:{path}"
    else:
        client_ip = request.client.host if request.client else "unknown"
        return f"ip_{client_ip}:{path[:20]}"


def _get_limit(path: str) -> tuple[int, float]:
    """Find the matching rate limit for a path."""
    for pattern, limit in LIMITS.items():
        if pattern in path:
            return limit
    return (60, 60)  # default: 60 req/min


def _clean_window(key: str, window_sec: float):
    """Remove expired timestamps from a window."""
    now = time.time()
    _window[key] = [ts for ts in _window[key] if now - ts < window_sec]


async def rate_limit_middleware(request: Request, call_next):
    """FastAPI middleware: enforce rate limits.

    Set STRESS_TEST=true to bypass all limits.
    """
    import os
    if os.environ.get("STRESS_TEST", "").lower() in ("true", "1", "yes"):
        return await call_next(request)

    path = request.url.path

    # Skip non-API routes and health check
    if not path.startswith("/api/") or path == "/api/auth/refresh":
        return await call_next(request)

    max_req, window_sec = _get_limit(path)
    key = _get_key(request)

    # Clean expired entries
    _clean_window(key, window_sec)

    # Check limit
    if len(_window[key]) >= max_req:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"请求过于频繁，请 {int(window_sec)} 秒后重试",
        )

    # Record this request
    _window[key].append(time.time())

    # Continue
    response = await call_next(request)
    return response
