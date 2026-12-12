"""统一登录：Java token 的服务端加密存储。

浏览器只持有 Agent JWT；Java token 留在服务端 Redis，供 Agent 调
/api/agent/** 时使用。密钥缺失时 fail-closed，绝不退化为明文存储。
"""

from __future__ import annotations

import base64
import hashlib
import json
import os

import redis.asyncio as aioredis
from cryptography.fernet import Fernet, InvalidToken

KEY_PREFIX = "agent:dianjian:token:"


class JavaTokenStoreUnavailable(RuntimeError):
    """Redis 不可用或加密密钥未配置。"""


def _derive_fernet_key(secret: str) -> bytes:
    """把任意长度的环境变量密钥派生成 Fernet 要求的 32 字节 base64key。"""
    digest = hashlib.sha256(secret.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest)


class JavaTokenStore:
    def __init__(
        self,
        redis_url: str | None = None,
        encryption_key: str | None = None,
        ttl_seconds: int | None = None,
        redis_client=None,
    ):
        self.redis_url = redis_url or os.getenv(
            "REDIS_URL", "redis://localhost:6379/0"
        )
        self.ttl_seconds = int(
            ttl_seconds
            if ttl_seconds is not None
            else os.getenv("JAVA_TOKEN_TTL_SECONDS", str(25 * 24 * 3600))
        )
        key = (
            encryption_key
            if encryption_key is not None
            else os.getenv("AGENT_TOKEN_ENC_KEY", "")
        )
        key = (key or "").strip()
        self._fernet = Fernet(_derive_fernet_key(key)) if key else None
        self._redis = redis_client

    @property
    def configured(self) -> bool:
        return self._fernet is not None

    def _client(self):
        if self._redis is None:
            self._redis = aioredis.from_url(
                self.redis_url, decode_responses=True
            )
        return self._redis

    @staticmethod
    def _key(agent_user_id: str) -> str:
        return f"{KEY_PREFIX}{agent_user_id}"

    def _encrypt(self, payload: dict) -> str:
        if self._fernet is None:
            raise JavaTokenStoreUnavailable(
                "AGENT_TOKEN_ENC_KEY 未配置，无法保存 Java 登录态"
            )
        raw = json.dumps(
            payload, ensure_ascii=False, separators=(",", ":")
        )
        return self._fernet.encrypt(raw.encode("utf-8")).decode("ascii")

    def _decrypt(self, value: str) -> dict:
        if self._fernet is None:
            raise JavaTokenStoreUnavailable(
                "AGENT_TOKEN_ENC_KEY 未配置，无法读取 Java 登录态"
            )
        try:
            raw = self._fernet.decrypt(value.encode("ascii"))
            return json.loads(raw.decode("utf-8"))
        except (InvalidToken, ValueError, TypeError) as exc:
            raise JavaTokenStoreUnavailable(
                "保存的 Java 登录态无法解密"
            ) from exc

    async def save(
        self,
        agent_user_id: str,
        java_user_id: int,
        token: str,
    ) -> None:
        if not agent_user_id or not token:
            raise ValueError("agent_user_id 和 token 不能为空")
        encrypted = self._encrypt(
            {"java_user_id": int(java_user_id), "token": token}
        )
        try:
            await self._client().set(
                self._key(agent_user_id), encrypted, ex=self.ttl_seconds
            )
        except Exception as exc:  # redis.exceptions.RedisError 及其子类
            raise JavaTokenStoreUnavailable(
                "Redis 不可用，无法保存 Java 登录态"
            ) from exc

    async def get(self, agent_user_id: str) -> tuple[int, str] | None:
        if not agent_user_id:
            return None
        try:
            value = await self._client().get(self._key(agent_user_id))
        except Exception as exc:
            raise JavaTokenStoreUnavailable(
                "Redis 不可用，无法读取 Java 登录态"
            ) from exc
        if not value:
            return None
        payload = self._decrypt(value)
        return int(payload["java_user_id"]), str(payload["token"])

    async def delete(self, agent_user_id: str) -> None:
        if not agent_user_id:
            return
        try:
            await self._client().delete(self._key(agent_user_id))
        except Exception as exc:
            raise JavaTokenStoreUnavailable(
                "Redis 不可用，无法删除 Java 登录态"
            ) from exc
