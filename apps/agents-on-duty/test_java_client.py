"""java_client 与统一登录 token 存储的单元测试。"""

import asyncio

import httpx
import pytest

from auth.java_token_store import JavaTokenStore, JavaTokenStoreUnavailable
from java_client.client import JavaClient
from java_client.confirmation import issue_confirmation_token
from java_client.errors import JavaApiError, JavaUnavailableError


def run(coro):
    return asyncio.run(coro)


def make_client(handler) -> JavaClient:
    return JavaClient(
        base_url="http://java.test",
        service_token="test-service-token",
        transport=httpx.MockTransport(handler),
    )


def test_get_order_injects_headers_and_unwraps_data():
    seen = {}

    def handler(request):
        seen["headers"] = request.headers
        return httpx.Response(
            200,
            json={"success": True, "data": {"orderId": 1, "status": "PAID"}},
        )

    data = run(
        make_client(handler).get_order(
            1, user_token="user-token", trace_id="trace-1"
        )
    )

    assert data == {"orderId": 1, "status": "PAID"}
    assert seen["headers"]["authorization"] == "Bearer user-token"
    assert seen["headers"]["x-service-token"] == "test-service-token"
    assert seen["headers"]["x-trace-id"] == "trace-1"
    assert "x-idempotency-key" not in seen["headers"]


def test_create_refund_injects_idempotency_and_camel_case_body():
    seen = {}

    def handler(request):
        seen["headers"] = request.headers
        seen["body"] = request.content.decode("utf-8")
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {"refundId": 9, "status": "REFUNDING"},
            },
        )

    data = run(
        make_client(handler).create_refund(
            order_id=1,
            reason_code="QUALITY_ISSUE",
            reason_text="商品有破损",
            confirmed=True,
            confirmation_token="confirm-token",
            idempotency_key="idem-1",
            user_token="user-token",
            trace_id="trace-2",
        )
    )

    assert data["refundId"] == 9
    assert seen["headers"]["x-idempotency-key"] == "idem-1"
    assert '"orderId":1' in seen["body"]
    assert '"reasonCode":"QUALITY_ISSUE"' in seen["body"]
    assert '"confirmationToken":"confirm-token"' in seen["body"]
    assert '"confirmed":true' in seen["body"]


def test_create_refund_delegated_omits_user_authorization():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["headers"] = request.headers
        seen["body"] = request.content.decode("utf-8")
        return httpx.Response(
            200,
            json={"success": True, "data": {"refundId": 10, "status": "REFUNDING"}},
        )

    data = run(
        make_client(handler).create_refund_delegated(
            order_id=1,
            reason_code="QUALITY_ISSUE",
            reason_text="商品有破损",
            confirmed=True,
            confirmation_token="confirm-token",
            idempotency_key="idem-delegated",
            trace_id="trace-3",
        )
    )

    assert data["refundId"] == 10
    assert seen["path"] == "/api/agent/refunds/delegated"
    assert "authorization" not in seen["headers"]
    assert seen["headers"]["x-service-token"] == "test-service-token"
    assert seen["headers"]["x-idempotency-key"] == "idem-delegated"
    assert '"confirmationToken":"confirm-token"' in seen["body"]


def test_write_requires_idempotency_key_before_http_call():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(200, json={"success": True, "data": {}})

    with pytest.raises(ValueError):
        run(
            make_client(handler).create_refund(
                order_id=1,
                reason_code="OTHER",
                reason_text="",
                confirmed=True,
                confirmation_token="t",
                idempotency_key="",
                user_token="u",
            )
        )
    assert calls["n"] == 0


def test_business_error_is_mapped_and_not_retriable():
    def handler(request):
        return httpx.Response(
            422,
            json={
                "success": False,
                "code": "BUSINESS_RULE_VIOLATION",
                "errorMsg": "超过退款时效",
            },
        )

    with pytest.raises(JavaApiError) as info:
        run(
            make_client(handler).create_refund(
                order_id=1,
                reason_code="NO_REASON",
                reason_text="",
                confirmed=True,
                confirmation_token="t",
                idempotency_key="idem-1",
                user_token="u",
            )
        )

    assert info.value.status_code == 422
    assert info.value.code == "BUSINESS_RULE_VIOLATION"
    assert info.value.retriable is False
    assert "超过退款时效" in info.value.message


def test_http_200_business_failure_is_parsed():
    def handler(request):
        return httpx.Response(
            200,
            json={"success": False, "errorMsg": "验证码错误"},
        )

    with pytest.raises(JavaApiError) as info:
        run(make_client(handler).login_with_code("13800138000", "000000"))

    assert info.value.status_code == 200
    assert info.value.code == "HTTP_200"
    assert info.value.message == "验证码错误"


def test_timeout_raises_unavailable_without_retry():
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        raise httpx.TimeoutException("timeout", request=request)

    with pytest.raises(JavaUnavailableError):
        run(make_client(handler).get_order(1, user_token="u"))

    assert calls["n"] == 1


def test_login_with_code_returns_token_string():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        return httpx.Response(
            200, json={"success": True, "data": "java-token"}
        )

    token = run(make_client(handler).login_with_code("13800138000", "123456"))

    assert token == "java-token"
    assert seen["path"] == "/user/login"


def test_send_login_code_uses_query_param():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        return httpx.Response(200, json={"success": True, "data": None})

    run(make_client(handler).send_login_code("13800138000"))

    assert "/user/code" in seen["url"]
    assert "phone=13800138000" in seen["url"]


def test_list_orders_returns_java_list():
    def handler(request):
        assert request.url.path == "/api/agent/orders"
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": [
                    {"orderId": 1, "status": "PAID", "amount": 29900}
                ],
            },
        )

    orders = run(
        make_client(handler).list_orders(user_token="java-token")
    )

    assert orders == [{"orderId": 1, "status": "PAID", "amount": 29900}]


def test_list_orders_rejects_non_list_payload():
    def handler(request):
        return httpx.Response(
            200, json={"success": True, "data": {"unexpected": True}}
        )

    with pytest.raises(JavaApiError):
        run(make_client(handler).list_orders(user_token="java-token"))


def test_list_refunds_returns_java_list():
    def handler(request):
        assert request.url.path == "/api/agent/refunds"
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": [{"refundId": 7, "status": "REFUNDED"}],
            },
        )

    refunds = run(
        make_client(handler).list_refunds(user_token="java-token")
    )

    assert refunds == [{"refundId": 7, "status": "REFUNDED"}]


def test_confirmation_token_matches_cross_language_vector():
    """与 Java ConfirmationTokenServiceTest 共用的固定测试向量。"""
    token = issue_confirmation_token(
        1001,
        2002,
        "test-confirm-secret",
        ttl_seconds=300,
        nonce="abcdef1234567890abcdef1234567890",
        now=4102444500,
    )

    assert token == (
        "v1.MTAwMToyMDAyOjQxMDI0NDQ4MDA6YWJjZGVmMTIzNDU2Nzg5MGFi"
        "Y2RlZjEyMzQ1Njc4OTA."
        "40729d62faf04ed4cf9c89a1af9960621924c7149e97e620d91e2b96287d2576"
    )


def test_confirmation_token_requires_secret():
    with pytest.raises(ValueError):
        issue_confirmation_token(1, 2, "")


class _FakeRedis:
    def __init__(self):
        self.data = {}

    async def set(self, key, value, ex=None):
        self.data[key] = value

    async def get(self, key):
        return self.data.get(key)

    async def delete(self, key):
        self.data.pop(key, None)


def test_java_token_store_encrypts_and_round_trips():
    redis = _FakeRedis()
    store = JavaTokenStore(
        redis_client=redis,
        encryption_key="unit-test-encryption-key",
        ttl_seconds=60,
    )

    run(store.save("agent-user-1", 123, "java-token-value"))
    stored = redis.data["agent:dianjian:token:agent-user-1"]
    assert "java-token-value" not in stored

    java_user_id, token = run(store.get("agent-user-1"))
    assert java_user_id == 123
    assert token == "java-token-value"

    run(store.delete("agent-user-1"))
    assert run(store.get("agent-user-1")) is None


def test_java_token_store_fails_closed_without_key():
    store = JavaTokenStore(
        redis_client=_FakeRedis(),
        encryption_key="",
        ttl_seconds=60,
    )

    with pytest.raises(JavaTokenStoreUnavailable):
        run(store.save("agent-user-1", 123, "java-token-value"))


def test_consume_handoff_ticket_uses_service_token_without_user_token():
    seen = {}

    def handler(request):
        seen["path"] = request.url.path
        seen["headers"] = request.headers
        seen["body"] = request.content.decode("utf-8")
        return httpx.Response(
            200,
            json={
                "success": True,
                "data": {
                    "id": 1010,
                    "phone": "13800138000",
                    "nickName": "管理员",
                    "javaToken": "java-token",
                },
            },
        )

    data = run(make_client(handler).consume_handoff_ticket("ticket-123"))

    assert data["id"] == 1010
    assert seen["path"] == "/api/agent/handoff/consume"
    assert "authorization" not in seen["headers"]
    assert seen["headers"]["x-service-token"] == "test-service-token"
    assert '"ticket":"ticket-123"' in seen["body"]
