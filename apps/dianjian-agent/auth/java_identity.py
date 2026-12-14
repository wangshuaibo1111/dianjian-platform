"""Java 登录态的进程级入口。

api.main 与 agents.ticket_handler 共用同一个 JavaTokenStore，
避免各自构造 Redis 客户端，也避免把用户 token 写进 LangGraph 检查点。
"""

from __future__ import annotations

from auth.java_token_store import JavaTokenStore, JavaTokenStoreUnavailable

java_token_store = JavaTokenStore()


async def get_java_token(user_id: str) -> str:
    """取用户保存的 Java token；没有登录态时返回空串。"""
    if not user_id:
        return ""
    info = await java_token_store.get(user_id)
    return info[1] if info else ""


__all__ = [
    "java_token_store",
    "get_java_token",
    "JavaTokenStoreUnavailable",
]
