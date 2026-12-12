"""guardrail 8 条规则的单元测试。"""

import asyncio
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from agents.action_proposal import ActionProposal
from agents.guardrail import evaluate_proposal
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


def _order(user: str = "user-a") -> dict:
    return next(
        item for item in svc.list_orders(user) if item["status"] == "delivered"
    )


def _proposal(order_id: str, **overrides) -> ActionProposal:
    args = {
        "order_id": order_id,
        "reason": "商品有划痕",
        "application_type": "no_reason",
    }
    args.update(overrides)
    return ActionProposal(
        tool="refund_apply", args=args, target_order=order_id
    )


def _evaluate(proposal, *, user_id="user-a", intent="ticket_handler",
              message="我要申请退款", now=None):
    return asyncio.run(
        evaluate_proposal(
            proposal,
            user_id=user_id,
            session_id="s-1",
            intent=intent,
            user_message=message,
            now=now,
        )
    )


def test_all_rules_pass_for_owned_order(isolated_db):
    order = _order()
    decision = _evaluate(_proposal(order["order_id"]))

    assert decision.allowed is True
    assert decision.risk_level == "high"
    assert decision.policy_ref
    assert all(check["passed"] for check in decision.checks)


def test_intent_whitelist_rejects_non_business_intent(isolated_db):
    order = _order()
    decision = _evaluate(
        _proposal(order["order_id"]), intent="knowledge_rag"
    )

    assert decision.allowed is False
    assert decision.reason.startswith("当前请求不是业务办理意图")


def test_complaint_without_execution_terms_is_rejected(isolated_db):
    order = _order()
    decision = _evaluate(
        _proposal(order["order_id"]), message="我要投诉你们"
    )

    assert decision.allowed is False
    assert "投诉类请求" in decision.reason


def test_missing_reason_is_rejected(isolated_db):
    order = _order()
    decision = _evaluate(_proposal(order["order_id"], reason=""))

    assert decision.allowed is False
    assert "退款原因" in decision.reason


def test_foreign_order_is_rejected(isolated_db):
    order = _order("user-a")
    decision = _evaluate(_proposal(order["order_id"]), user_id="user-b")

    assert decision.allowed is False
    assert "无权访问" in decision.reason


def test_amount_over_limit_is_rejected(isolated_db):
    order = _order()
    with sqlite3.connect(isolated_db) as db:
        db.execute(
            "UPDATE orders SET amount_cents = 300000 WHERE id = ?",
            (order["order_id"],),
        )

    decision = _evaluate(_proposal(order["order_id"]))

    assert decision.allowed is False
    assert "单笔上限" in decision.reason


def test_over_seven_days_is_rejected(isolated_db):
    order = _order()
    old = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat()
    with sqlite3.connect(isolated_db) as db:
        db.execute(
            "UPDATE orders SET delivered_at = ? WHERE id = ?",
            (old, order["order_id"]),
        )

    decision = _evaluate(_proposal(order["order_id"]))

    assert decision.allowed is False
    assert "7 天" in decision.reason


def test_duplicate_proposal_within_24h_is_rejected(isolated_db):
    order = _order()
    first = svc.create_refund_proposal(
        "user-a",
        order["order_id"],
        "商品有划痕",
        "idem-guardrail-1",
        session_id="s-first",
        application_type="no_reason",
    )
    assert first["status"] == "pending_review"

    decision = _evaluate(_proposal(order["order_id"]))

    assert decision.allowed is False
    assert "24 小时内" in decision.reason


def test_unknown_tool_is_rejected(isolated_db):
    fake = SimpleNamespace(tool="ticket_create", args={}, target_order="")
    decision = asyncio.run(
        evaluate_proposal(
            fake,
            user_id="user-a",
            session_id="s-1",
            intent="ticket_handler",
            user_message="申请退款",
        )
    )

    assert decision.allowed is False
    assert "不支持的写操作" in decision.reason
