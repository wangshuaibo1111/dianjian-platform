"""ActionProposal 结构、TTL 与内容哈希测试。"""

import time

import pytest

from agents.action_proposal import ActionProposal


def test_content_hash_is_stable_for_same_semantics():
    first = ActionProposal(
        tool="refund_apply",
        args={"order_id": "1", "reason": "划痕", "application_type": "no_reason"},
        target_order="1",
    )
    second = ActionProposal(
        tool="refund_apply",
        args={"application_type": "no_reason", "reason": "划痕", "order_id": "1"},
        target_order="1",
    )

    assert first.content_hash == second.content_hash


def test_content_hash_changes_when_args_change():
    first = ActionProposal(
        tool="refund_apply",
        args={"order_id": "1", "reason": "划痕"},
        target_order="1",
    )
    second = ActionProposal(
        tool="refund_apply",
        args={"order_id": "1", "reason": "破损"},
        target_order="1",
    )

    assert first.content_hash != second.content_hash


def test_proposal_expires_after_ttl():
    proposal = ActionProposal(
        tool="refund_apply",
        args={"order_id": "1", "reason": "划痕"},
        target_order="1",
        ttl_seconds=10,
        created_at=time.time(),
    )

    assert proposal.is_expired() is False
    assert proposal.is_expired(now=proposal.created_at + 11) is True


def test_to_dict_contains_resume_fields():
    proposal = ActionProposal(
        tool="refund_apply",
        args={"order_id": "1", "reason": "划痕"},
        target_order="1",
    )
    payload = proposal.to_dict()

    assert payload["proposal_id"].startswith("AP-")
    assert payload["tool"] == "refund_apply"
    assert payload["target_order"] == "1"
    assert payload["ttl"] == 900
    assert payload["status"] == "proposed"
    assert len(payload["content_hash"]) == 64


def test_invalid_write_tool_is_rejected():
    with pytest.raises(ValueError):
        ActionProposal(
            tool="order_query",
            args={"order_id": "1"},
            target_order="1",
        )
