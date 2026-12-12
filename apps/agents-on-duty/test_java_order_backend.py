"""ORDER_BACKEND=java：订单投影、guardrail Java 分支与字段归一化。"""

import asyncio
from datetime import datetime, timezone

import pytest

import agents.guardrail as guardrail_module
import api.main as api_main
from agents.action_proposal import ActionProposal
from agents.guardrail import evaluate_proposal
from agents.java_orders import normalize_java_order
from java_client.errors import JavaApiError
from storage import after_sales as svc


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    import auth.database as auth_database

    monkeypatch.setenv(
        "AFTER_SALES_DB_PATH", str(tmp_path / "after_sales.sqlite3")
    )
    monkeypatch.setattr(
        auth_database, "DATABASE_PATH", tmp_path / "auth.sqlite3"
    )
    auth_database.init_database()
    return tmp_path / "after_sales.sqlite3"


def _proposal(order_id="123456789"):
    return ActionProposal(
        tool="refund_apply",
        args={
            "order_id": order_id,
            "reason": "商品有破损",
            "application_type": "no_reason",
        },
        target_order=order_id,
    )


class _FakeJavaOrders:
    def __init__(self, order=None, error=None):
        self.order = order
        self.error = error
        self.calls = []

    async def get_order(self, order_id, *, user_token, trace_id=None):
        self.calls.append((order_id, user_token))
        if self.error:
            raise self.error
        return self.order

    async def list_orders(self, *, user_token, trace_id=None):
        self.calls.append(("list", user_token))
        if self.error:
            raise self.error
        return [self.order] if self.order else []


def _java_order(**overrides):
    now = datetime.now(timezone.utc).isoformat()
    order = {
        "orderId": 123456789,
        "userId": 123,
        "voucherId": 9,
        "status": "PAID",
        "amount": 29900,
        "createdAt": now,
        "payTime": now,
        "refundable": True,
        "refundBlockedReason": None,
        "refundDeadline": now,
        "refundId": None,
        "refundStatus": None,
    }
    order.update(overrides)
    return order


def test_create_proposal_with_java_order_projection(isolated_db):
    now = datetime.now(timezone.utc).isoformat()
    result = svc.create_refund_proposal(
        "user-a",
        "123456789",
        "商品有破损",
        "idem-java-1",
        session_id="s-java",
        application_type="no_reason",
        order_verified=True,
        order_snapshot={
            "order_id": "123456789",
            "user_id": "user-a",
            "amount_cents": 29900,
            "delivered_at": now,
            "product": "券 9",
            "product_type": "normal",
        },
    )

    assert result["status"] == "pending_review"
    assert result["order_id"] == "123456789"
    assert result["reason_code"] == "NO_REASON"

    projection = svc.get_order("user-a", "123456789")
    assert projection["order_id"] == "123456789"
    assert projection["amount_cents"] == 29900


def test_guardrail_java_backend_allows_paid_order(monkeypatch, isolated_db):
    fake = _FakeJavaOrders(order=_java_order())
    monkeypatch.setattr(guardrail_module, "java_api_client", fake)

    decision = asyncio.run(
        evaluate_proposal(
            _proposal(),
            user_id="user-a",
            session_id="s-1",
            intent="ticket_handler",
            user_message="申请退款",
            order_backend="java",
            user_token="java-token",
        )
    )

    assert decision.allowed is True
    assert decision.risk_level == "high"
    assert decision.order["amount_cents"] == 29900
    assert fake.calls == [("123456789", "java-token")]


def test_guardrail_java_backend_rejects_unrefundable(monkeypatch, isolated_db):
    fake = _FakeJavaOrders(
        order=_java_order(
            refundable=False,
            refundBlockedReason="REFUND_WINDOW_EXPIRED",
        )
    )
    monkeypatch.setattr(guardrail_module, "java_api_client", fake)

    decision = asyncio.run(
        evaluate_proposal(
            _proposal(),
            user_id="user-a",
            session_id="s-1",
            intent="ticket_handler",
            user_message="申请退款",
            order_backend="java",
            user_token="java-token",
        )
    )

    assert decision.allowed is False
    assert "退款时效" in decision.reason


def test_guardrail_java_backend_requires_token(isolated_db):
    decision = asyncio.run(
        evaluate_proposal(
            _proposal(),
            user_id="user-a",
            session_id="s-1",
            intent="ticket_handler",
            user_message="申请退款",
            order_backend="java",
            user_token="",
        )
    )

    assert decision.allowed is False
    assert "未登录 Java" in decision.reason


def test_guardrail_java_backend_maps_forbidden(monkeypatch, isolated_db):
    fake = _FakeJavaOrders(
        error=JavaApiError(403, "FORBIDDEN", "该订单不属于当前用户")
    )
    monkeypatch.setattr(guardrail_module, "java_api_client", fake)

    decision = asyncio.run(
        evaluate_proposal(
            _proposal(),
            user_id="user-a",
            session_id="s-1",
            intent="ticket_handler",
            user_message="申请退款",
            order_backend="java",
            user_token="java-token",
        )
    )

    assert decision.allowed is False
    assert "无权" in decision.reason


def test_api_orders_uses_java_backend(monkeypatch):
    monkeypatch.setattr(api_main, "order_backend", lambda: "java")
    monkeypatch.setattr(
        api_main,
        "get_java_token",
        lambda user_id: _async_value("java-token"),
    )
    monkeypatch.setattr(
        api_main,
        "java_api_client",
        _FakeJavaOrders(order=_java_order()),
    )

    result = asyncio.run(api_main.orders({"id": "user-a"}))

    assert len(result["orders"]) == 1
    assert result["orders"][0]["order_id"] == "123456789"
    assert result["orders"][0]["status"] == "paid"
    assert result["orders"][0]["refundable"] is True


def test_api_create_refund_uses_guardrail_and_java_order(
    monkeypatch, isolated_db
):
    monkeypatch.setattr(api_main, "order_backend", lambda: "java")
    monkeypatch.setattr(
        api_main,
        "get_java_token",
        lambda user_id: _async_value("java-token"),
    )
    monkeypatch.setattr(
        guardrail_module,
        "java_api_client",
        _FakeJavaOrders(order=_java_order()),
    )

    result = asyncio.run(
        api_main.create_refund(
            api_main.RefundRequest(
                order_id="123456789",
                reason="商品有破损",
                application_type="no_reason",
            ),
            "idem-api-java",
            {"id": "user-a"},
        )
    )

    assert result["status"] == "pending_review"
    assert result["order_id"] == "123456789"
    assert result["reason_code"] == "NO_REASON"
    stored = svc.get_refund_review(result["id"])
    assert stored["content_hash"]
    assert stored["order_status"] == "delivered"


def _async_value(value):
    async def _inner(*args, **kwargs):
        return value

    return _inner()


def test_normalize_java_order_for_agent_ui():
    normalized = normalize_java_order(_java_order())

    assert normalized["order_id"] == "123456789"
    assert normalized["status"] == "paid"
    assert normalized["amount_cents"] == 29900
    assert normalized["product"] == "券 9"
    assert "mock" not in normalized
