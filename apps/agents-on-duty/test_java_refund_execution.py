"""HITL 批准后调用 Java 权威层执行退款的单元测试。"""

import asyncio
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

import api.main as api_main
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
    # 代执行通过 external_id 恢复 Java 用户 ID；固定 id 便于断言。
    user = auth_database.upsert_external_user("dianjian:123", "测试客户")
    with sqlite3.connect(auth_database.DATABASE_PATH) as db:
        db.execute("UPDATE users SET id = 'user-a' WHERE id = ?", (user["id"],))
    return tmp_path / "after_sales.sqlite3"


@pytest.fixture
def proposal(isolated_db):
    # 先触发建表，再插入一条 Java 风格（数字 ID）的已签收订单。
    svc.list_orders("user-a")
    with sqlite3.connect(isolated_db) as db:
        db.execute(
            "INSERT OR REPLACE INTO orders "
            "(id, user_id, status, amount_cents, delivered_at, product, product_type) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                "123456789",
                "user-a",
                "delivered",
                29900,
                datetime.now(timezone.utc).isoformat(),
                "测试商品",
                "normal",
            ),
        )
    created = svc.create_refund_proposal(
        "user-a",
        "123456789",
        "商品有破损",
        "idem-refund-1",
        session_id="session-1",
        application_type="quality_issue",
    )
    assert created["status"] == "pending_review"
    assert created["reason_code"] == "QUALITY_ISSUE"
    assert created["idempotency_key"] == "idem-refund-1"
    assert created["java_refund_id"] is None
    return created


class FakeJavaClient:
    def __init__(self, response=None, error=None):
        self.response = response or {
            "refundId": 90001,
            "orderId": 1,
            "status": "REFUNDING",
            "idempotentReplay": False,
        }
        self.error = error
        self.calls = []

    async def create_refund_delegated(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.response


def test_execute_java_refund_calls_authority_and_records_refund_id(
    proposal, monkeypatch
):
    monkeypatch.setenv("AGENT_CONFIRM_SECRET", "test-confirm-secret")
    client = FakeJavaClient()
    monkeypatch.setattr(api_main, "java_api_client", client)

    result = asyncio.run(
        api_main._execute_java_refund(proposal["id"], "user-a")
    )

    assert result["executed"] is True
    assert result["java"]["refundId"] == 90001
    assert len(client.calls) == 1
    call = client.calls[0]
    assert call["order_id"] == int(proposal["order_id"])
    assert call["reason_code"] == "QUALITY_ISSUE"
    assert call["reason_text"] == "商品有破损"
    assert call["confirmed"] is True
    assert call["idempotency_key"] == "idem-refund-1"
    assert "user_token" not in call, "代执行不应依赖客户 Java token"
    assert call["confirmation_token"].startswith("v1.")
    assert len(call["confirmation_token"].split(".")) == 3

    stored = svc.get_refund_review(proposal["id"])
    assert stored["java_refund_id"] == "90001"
    assert stored["java_status"] == "REFUNDING"
    assert stored["executed_at"]


def test_execute_java_refund_requires_unified_identity(proposal, monkeypatch):
    monkeypatch.setenv("AGENT_CONFIRM_SECRET", "test-confirm-secret")
    monkeypatch.setattr(
        api_main,
        "get_user_by_id",
        lambda _uid: {"disabled": 0, "external_id": None},
    )
    monkeypatch.setattr(api_main, "java_api_client", FakeJavaClient())

    with pytest.raises(ValueError, match="未绑定统一登录"):
        asyncio.run(api_main._execute_java_refund(proposal["id"], "user-a"))


def test_execute_java_refund_does_not_mark_on_java_error(proposal, monkeypatch):
    monkeypatch.setenv("AGENT_CONFIRM_SECRET", "test-confirm-secret")
    error = JavaApiError(422, "BUSINESS_RULE_VIOLATION", "超过退款时效")
    monkeypatch.setattr(
        api_main, "java_api_client", FakeJavaClient(error=error)
    )

    with pytest.raises(JavaApiError):
        asyncio.run(api_main._execute_java_refund(proposal["id"], "user-a"))

    stored = svc.get_refund_review(proposal["id"])
    assert stored["java_refund_id"] is None
    assert stored["java_status"] is None


def test_execute_java_refund_is_idempotent_after_success(
    proposal, monkeypatch
):
    monkeypatch.setenv("AGENT_CONFIRM_SECRET", "test-confirm-secret")
    client = FakeJavaClient()
    monkeypatch.setattr(api_main, "java_api_client", client)

    asyncio.run(api_main._execute_java_refund(proposal["id"], "user-a"))
    second = asyncio.run(
        api_main._execute_java_refund(proposal["id"], "user-a")
    )

    assert len(client.calls) == 1, "已执行过时不应再次调用 Java"
    assert second["java"]["idempotentReplay"] is True

    # 已提交权威层的提案不能被用户撤回。
    cancelled = svc.cancel_refund("user-a", proposal["id"])
    assert cancelled["error"] == "already_executed"


def test_execute_rejects_expired_proposal(proposal, isolated_db):
    old = (datetime.now(timezone.utc) - timedelta(minutes=16)).isoformat()
    with sqlite3.connect(isolated_db) as db:
        db.execute(
            "UPDATE refund_requests SET created_at = ? WHERE id = ?",
            (old, proposal["id"]),
        )

    with pytest.raises(ValueError, match="过期"):
        asyncio.run(api_main._execute_java_refund(proposal["id"], "user-a"))


def test_execute_rejects_changed_content_hash(proposal, isolated_db):
    with sqlite3.connect(isolated_db) as db:
        db.execute(
            "UPDATE refund_requests SET content_hash = ? WHERE id = ?",
            ("deadbeef", proposal["id"]),
        )

    with pytest.raises(ValueError, match="内容已变化"):
        asyncio.run(api_main._execute_java_refund(proposal["id"], "user-a"))
