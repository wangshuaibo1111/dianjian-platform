"""confirmationToken 签发：与 Java ConfirmationTokenService 逐字节一致。

格式：v1.<base64url(orderId:userId:expiresAtEpochSecond:nonce)>.<hexHmacSha256(base64url段)>

注意：
- 签名对象是 base64url 字符串，不是原始 payload；
- base64url 不带 padding；
- nonce 不能包含冒号（Java 按冒号切分必须正好 4 段）。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time
import uuid


def issue_confirmation_token(
    order_id: int | str,
    java_user_id: int | str,
    secret: str,
    ttl_seconds: int = 300,
    *,
    nonce: str | None = None,
    now: float | None = None,
) -> str:
    """签发一次性的 HITL 确认令牌。

    Args:
        order_id: Java 订单 ID（Long）。
        java_user_id: Java 用户 ID（Long），不是 Agent 本地用户 ID。
        secret: 与 Java 端一致的 AGENT_CONFIRM_SECRET。
        ttl_seconds: 有效期，建议 300 秒。
        nonce: 测试可注入；默认 32 位十六进制 UUID。
        now: 测试可注入的当前时间戳（秒）。
    """
    secret = (secret or "").strip()
    if not secret:
        raise ValueError("AGENT_CONFIRM_SECRET 未配置，无法签发确认令牌")
    if int(ttl_seconds) <= 0:
        raise ValueError("ttl_seconds 必须大于 0")

    expires_at = int(time.time() if now is None else now) + int(ttl_seconds)
    nonce = nonce or uuid.uuid4().hex
    if ":" in str(nonce):
        raise ValueError("nonce 不能包含冒号")

    payload = f"{order_id}:{java_user_id}:{expires_at}:{nonce}"
    encoded = (
        base64.urlsafe_b64encode(payload.encode("utf-8"))
        .rstrip(b"=")
        .decode("ascii")
    )
    signature = hmac.new(
        secret.encode("utf-8"),
        encoded.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"v1.{encoded}.{signature}"
