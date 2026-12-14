"""Java 权威层 HTTP 客户端。

设计约束（对应改造目标 §3.1）：
- 统一附加 Authorization / X-Service-Token / X-Idempotency-Key / X-Trace-Id；
- 写操作超时不重试，调用方只允许用同一个幂等键重试或查状态；
- 统一解析 Java 的 Result 外层：成功取 data，失败抛 JavaApiError。
"""

from __future__ import annotations

import os
from urllib.parse import quote

import httpx

from java_client.errors import JavaApiError, JavaUnavailableError
from tracing.request_context import get_request_id

DEFAULT_BASE_URL = "http://127.0.0.1:8081"
MAX_IDEMPOTENCY_KEY_LENGTH = 64


class JavaClient:
    """Java 权威层客户端；不做自动重试。"""

    def __init__(
        self,
        base_url: str | None = None,
        service_token: str | None = None,
        timeout: httpx.Timeout | float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.base_url = (
            base_url
            if base_url is not None
            else os.getenv("JAVA_BASE_URL", DEFAULT_BASE_URL)
        ).rstrip("/")
        self.service_token = (
            service_token
            if service_token is not None
            else os.getenv("AGENT_SERVICE_TOKEN", "")
        )
        self.timeout = timeout or httpx.Timeout(10.0, connect=3.0)
        # 测试注入 MockTransport；生产为 None（httpx 自己建连接池）。
        self._transport = transport

    # ------------------------------------------------------------------
    # 协议层
    # ------------------------------------------------------------------

    def _headers(
        self,
        *,
        user_token: str | None = None,
        idempotency_key: str | None = None,
        trace_id: str | None = None,
    ) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if user_token:
            headers["Authorization"] = f"Bearer {user_token}"
        if self.service_token:
            headers["X-Service-Token"] = self.service_token
        if idempotency_key:
            headers["X-Idempotency-Key"] = idempotency_key
        trace = trace_id if trace_id is not None else (get_request_id() or "")
        if trace:
            headers["X-Trace-Id"] = trace
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        *,
        user_token: str | None = None,
        idempotency_key: str | None = None,
        json_body: dict | None = None,
        trace_id: str | None = None,
    ):
        headers = self._headers(
            user_token=user_token,
            idempotency_key=idempotency_key,
            trace_id=trace_id,
        )
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                timeout=self.timeout,
                transport=self._transport,
                # 本机联调时不要被系统代理劫持到 502。
                trust_env=False,
            ) as client:
                response = await client.request(
                    method, path, headers=headers, json=json_body
                )
        except httpx.TimeoutException as exc:
            raise JavaUnavailableError("Java 权威层响应超时") from exc
        except httpx.HTTPError as exc:
            raise JavaUnavailableError(
                f"Java 权威层连接失败：{type(exc).__name__}"
            ) from exc
        return self._parse_response(response)

    @staticmethod
    def _parse_response(response: httpx.Response):
        try:
            payload = response.json()
        except ValueError as exc:
            raise JavaApiError(
                response.status_code,
                "INVALID_RESPONSE",
                f"HTTP {response.status_code}",
            ) from exc

        if isinstance(payload, dict) and payload.get("success") is True:
            return payload.get("data")

        code = ""
        message = ""
        if isinstance(payload, dict):
            code = str(payload.get("code") or "")
            message = str(payload.get("errorMsg") or payload.get("message") or "")
            # 登录等既有接口失败时是 HTTP 200 + success=false，没有 code。
            if not code:
                code = f"HTTP_{response.status_code}"
        raise JavaApiError(response.status_code, code, message, retriable=False)

    @staticmethod
    def _require_idempotency_key(key: str | None) -> str:
        key = (key or "").strip()
        if not key:
            raise ValueError("写操作必须提供 X-Idempotency-Key")
        if len(key) > MAX_IDEMPOTENCY_KEY_LENGTH:
            raise ValueError(
                f"X-Idempotency-Key 不能超过 {MAX_IDEMPOTENCY_KEY_LENGTH} 个字符"
            )
        return key

    # ------------------------------------------------------------------
    # 只读接口
    # ------------------------------------------------------------------

    async def get_order(
        self,
        order_id: int | str,
        *,
        user_token: str,
        trace_id: str | None = None,
    ) -> dict:
        return await self._request(
            "GET",
            f"/api/agent/orders/{quote(str(order_id), safe='')}",
            user_token=user_token,
            trace_id=trace_id,
        )

    async def list_orders(
        self,
        *,
        user_token: str,
        trace_id: str | None = None,
    ) -> list[dict]:
        data = await self._request(
            "GET",
            "/api/agent/orders",
            user_token=user_token,
            trace_id=trace_id,
        )
        if not isinstance(data, list):
            raise JavaApiError(
                200, "INVALID_RESPONSE", "Java 订单列表格式不正确"
            )
        return data

    async def get_logistics(
        self,
        order_id: int | str,
        *,
        user_token: str,
        trace_id: str | None = None,
    ) -> dict:
        return await self._request(
            "GET",
            f"/api/agent/orders/{quote(str(order_id), safe='')}/logistics",
            user_token=user_token,
            trace_id=trace_id,
        )

    async def list_refunds(
        self,
        *,
        user_token: str,
        trace_id: str | None = None,
    ) -> list[dict]:
        data = await self._request(
            "GET",
            "/api/agent/refunds",
            user_token=user_token,
            trace_id=trace_id,
        )
        if not isinstance(data, list):
            raise JavaApiError(
                200, "INVALID_RESPONSE", "Java 退款列表格式不正确"
            )
        return data

    async def get_refund_status(
        self,
        refund_id: int | str,
        *,
        user_token: str,
        trace_id: str | None = None,
    ) -> dict:
        return await self._request(
            "GET",
            f"/api/agent/refunds/{quote(str(refund_id), safe='')}",
            user_token=user_token,
            trace_id=trace_id,
        )

    # ------------------------------------------------------------------
    # 写接口（无自动重试）
    # ------------------------------------------------------------------

    async def create_refund(
        self,
        *,
        order_id: int | str,
        reason_code: str,
        reason_text: str,
        confirmed: bool,
        confirmation_token: str,
        idempotency_key: str,
        user_token: str,
        trace_id: str | None = None,
    ) -> dict:
        key = self._require_idempotency_key(idempotency_key)
        return await self._request(
            "POST",
            "/api/agent/refunds",
            user_token=user_token,
            idempotency_key=key,
            trace_id=trace_id,
            json_body={
                "orderId": order_id,
                "reasonCode": reason_code,
                "reasonText": reason_text or "",
                "confirmed": bool(confirmed),
                "confirmationToken": confirmation_token,
            },
        )

    async def create_refund_delegated(
        self,
        *,
        order_id: int | str,
        reason_code: str,
        reason_text: str,
        confirmed: bool,
        confirmation_token: str,
        idempotency_key: str,
        trace_id: str | None = None,
    ) -> dict:
        """服务端代执行退款：只带服务令牌 + 确认令牌，不带客户 Authorization。

        Java 从确认令牌中恢复用户身份并校验订单归属；适用于客户已退出登录的
        异步 HITL 场景。
        """
        key = self._require_idempotency_key(idempotency_key)
        return await self._request(
            "POST",
            "/api/agent/refunds/delegated",
            idempotency_key=key,
            trace_id=trace_id,
            json_body={
                "orderId": order_id,
                "reasonCode": reason_code,
                "reasonText": reason_text or "",
                "confirmed": bool(confirmed),
                "confirmationToken": confirmation_token,
            },
        )

    async def consume_handoff_ticket(self, ticket: str) -> dict:
        """用服务令牌消费 Java 一次性 handoff ticket，返回用户与 Java token。"""
        if not ticket or not ticket.strip():
            raise ValueError("ticket 不能为空")
        return await self._request(
            "POST",
            "/api/agent/handoff/consume",
            json_body={"ticket": ticket.strip()},
        )

    async def cancel_order(
        self,
        *,
        order_id: int | str,
        reason: str,
        confirmed: bool,
        confirmation_token: str,
        idempotency_key: str,
        user_token: str,
        trace_id: str | None = None,
    ) -> dict:
        key = self._require_idempotency_key(idempotency_key)
        return await self._request(
            "POST",
            f"/api/agent/orders/{quote(str(order_id), safe='')}/cancel",
            user_token=user_token,
            idempotency_key=key,
            trace_id=trace_id,
            json_body={
                "reason": reason or "",
                "confirmed": bool(confirmed),
                "confirmationToken": confirmation_token,
            },
        )

    # ------------------------------------------------------------------
    # 统一登录（dianjian 既有接口）
    # ------------------------------------------------------------------

    async def send_login_code(self, phone: str) -> None:
        """调用 dianjian 发送验证码（无鉴权）。"""
        await self._request(
            "POST",
            f"/user/code?phone={quote(phone, safe='')}",
        )

    async def login_with_code(self, phone: str, code: str) -> str:
        """用手机号+验证码登录 dianjian，返回其 Redis token。"""
        data = await self._request(
            "POST",
            "/user/login",
            json_body={"phone": phone, "code": code},
        )
        if not isinstance(data, str) or not data:
            raise JavaApiError(200, "INVALID_RESPONSE", "Java 登录未返回 token")
        return data

    async def sync_user_role(self, java_user_id: int | str, role: str) -> None:
        """把 Agent 平台角色同步到 Java 镜像，供 Java 管理接口鉴权使用。"""
        await self._request(
            "POST",
            f"/api/agent/users/{quote(str(java_user_id), safe='')}/role",
            json_body={"role": role},
        )

    async def get_java_user(self, user_token: str) -> dict:
        """用 Java token 获取当前用户（UserDTO）。"""
        data = await self._request(
            "GET",
            "/user/me",
            user_token=user_token,
        )
        if not isinstance(data, dict) or data.get("id") is None:
            raise JavaApiError(200, "INVALID_RESPONSE", "Java 用户信息缺少 id")
        return data
