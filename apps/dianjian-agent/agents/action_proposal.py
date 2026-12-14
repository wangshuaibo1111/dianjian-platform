"""ActionProposal：LLM 只产出结构化提案，不直接执行写操作。

三要素（对应简历话术）：操作类型 + 参数 + TTL + 内容哈希。
内容哈希绑定工具、参数和订单号，人工确认时展示，执行前可重新校验，
防止「批准后参数被换掉」。
"""

from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

# 目前只有退款申请是受控写操作；取消订单在接入 Java 后加入。
WRITE_TOOLS = {"refund_apply", "cancel_order"}

# 提案默认 15 分钟内必须完成人工确认；演示环境可通过
# ACTION_PROPOSAL_TTL_SECONDS 放宽（如 86400），执行侧使用同一变量。
DEFAULT_TTL_SECONDS = int(
    os.getenv("ACTION_PROPOSAL_TTL_SECONDS", "900")
)


def _canonical_args(args: dict[str, Any]) -> str:
    """参数规范化：排序键、紧凑分隔符、保留中文，保证哈希稳定。"""
    return json.dumps(
        args,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def compute_content_hash(
    tool: str, args: dict[str, Any], order_id: str
) -> str:
    """内容哈希 = sha256(工具 + 规范化参数 + 订单号)。

    执行前用同一函数复算，防止「批准后参数被换掉」。
    """
    payload = {
        "tool": tool,
        "args": args,
        "order_id": str(order_id),
    }
    return hashlib.sha256(
        _canonical_args(payload).encode("utf-8")
    ).hexdigest()


@dataclass
class ActionProposal:
    tool: str
    args: dict[str, Any]
    target_order: str
    reason_code: str = ""
    risk_level: str = "high"
    amount: int | None = None
    policy_ref: str = ""
    proposal_id: str = field(
        default_factory=lambda: "AP-" + uuid.uuid4().hex.upper()
    )
    ttl_seconds: int = DEFAULT_TTL_SECONDS
    created_at: float = field(default_factory=time.time)
    status: str = "proposed"
    content_hash: str = ""

    def __post_init__(self) -> None:
        if self.tool not in WRITE_TOOLS:
            raise ValueError(f"不支持写操作提案: {self.tool}")
        self.target_order = str(self.target_order or "")
        self.content_hash = self._compute_hash()

    def _compute_hash(self) -> str:
        return compute_content_hash(
            self.tool, self.args, self.target_order
        )

    @property
    def expires_at(self) -> float:
        return self.created_at + self.ttl_seconds

    def is_expired(self, now: float | None = None) -> bool:
        return (time.time() if now is None else now) > self.expires_at

    def to_dict(self) -> dict[str, Any]:
        return {
            "proposal_id": self.proposal_id,
            "tool": self.tool,
            "args": self.args,
            "target_order": self.target_order,
            "reason_code": self.reason_code,
            "risk_level": self.risk_level,
            "amount": self.amount,
            "policy_ref": self.policy_ref,
            "ttl": self.ttl_seconds,
            "proposal_ttl_seconds": self.ttl_seconds,
            "expires_at": self.expires_at,
            "status": self.status,
            "content_hash": self.content_hash,
        }
