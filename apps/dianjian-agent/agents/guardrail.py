"""写操作代码级校验链：按顺序检查，首个失败即止。

对应改造目标 §3.3 的 8 条规则：
① 工具存在 ② 意图白名单 ③ 参数 schema ④ 订单归属
⑤ 金额上限 ⑥ 政策数字规则 ⑦ 24h 防重复 ⑧ 风险分级。

关键设计：规则写在代码里，不写在提示词里。模型幻觉或提示词注入
都无法绕过这里的检查；通过后才允许创建提案并进入 HITL。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from agents.action_proposal import ActionProposal, WRITE_TOOLS
from java_client.client import JavaClient
from java_client.errors import JavaApiError
from storage.after_sales import get_order, has_recent_refund_proposal
from storage.after_sales_policy import check_refund_eligibility

# 测试可替换；生产为无状态客户端。
java_api_client = JavaClient()

_BLOCKED_REASONS = {
    "ORDER_UNKNOWN": "订单状态未知，无法办理退款",
    "ORDER_UNPAID": "订单尚未支付，无需退款",
    "ORDER_USED": "订单已核销，不支持退款",
    "ORDER_CANCELLED": "订单已取消",
    "REFUND_IN_PROGRESS": "该订单已有进行中的退款",
    "ALREADY_REFUNDED": "该订单已退款",
    "REFUND_WINDOW_EXPIRED": "已超过退款时效",
}


def _refund_blocked_message(code: str | None) -> str:
    return _BLOCKED_REASONS.get(str(code or ""), "当前订单不满足退款条件")

# 单笔退款金额上限（分）；超过直接拒绝，避免一个提案掏空账户。
MAX_REFUND_AMOUNT_CENTS = int(
    os.getenv("MAX_REFUND_AMOUNT_CENTS", "200000")
)
# 同一订单 24 小时内不允许重复提案。
DUPLICATE_WINDOW_HOURS = 24

# 投诉/情绪类表达本身不应触发写操作；除非用户同时明确说了退款/取消。
_COMPLAINT_TERMS = ("投诉", "差评", "举报", "曝光", "告你们")
_EXECUTION_TERMS = ("退款", "退货", "取消订单", "售后", "退钱")
_ALLOWED_APPLICATION_TYPES = {None, "", "no_reason", "quality_issue"}


@dataclass
class GuardrailDecision:
    allowed: bool
    risk_level: str
    reason: str
    policy_ref: str = ""
    order: dict | None = None
    checks: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "allowed": self.allowed,
            "risk_level": self.risk_level,
            "reason": self.reason,
            "policy_ref": self.policy_ref,
            "checks": self.checks,
        }


def _reject(
    rule: str,
    reason: str,
    *,
    checks: list[dict],
    order: dict | None = None,
) -> GuardrailDecision:
    checks = [*checks, {"rule": rule, "passed": False, "reason": reason}]
    return GuardrailDecision(
        allowed=False,
        risk_level="high",
        reason=reason,
        order=order,
        checks=checks,
    )


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except (ValueError, TypeError):
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed


async def evaluate_proposal(
    proposal: ActionProposal,
    *,
    user_id: str,
    session_id: str,
    intent: str,
    user_message: str,
    now: datetime | None = None,
    order_backend: str = "local",
    user_token: str = "",
) -> GuardrailDecision:
    """执行 8 条校验；返回 allowed / reason / 风险等级。"""
    now = now or datetime.now(timezone.utc)
    checks: list[dict] = []

    def passed(rule: str) -> None:
        checks.append({"rule": rule, "passed": True})

    # ① 工具存在且在白名单
    if proposal.tool not in WRITE_TOOLS:
        return _reject(
            "tool_whitelist",
            f"不支持的写操作：{proposal.tool}",
            checks=checks,
        )
    passed("tool_whitelist")

    # ② 意图白名单：只有业务办理意图能碰写工具
    if intent != "ticket_handler":
        return _reject(
            "intent_whitelist",
            "当前请求不是业务办理意图，不能执行写操作",
            checks=checks,
        )
    if any(term in user_message for term in _COMPLAINT_TERMS) and not any(
        term in user_message for term in _EXECUTION_TERMS
    ):
        return _reject(
            "intent_whitelist",
            "投诉类请求不能直接触发退款，请转人工处理",
            checks=checks,
        )
    passed("intent_whitelist")

    # ③ 参数 schema 严格校验
    args = proposal.args or {}
    order_id = str(args.get("order_id") or "").strip()
    reason = str(args.get("reason") or "").strip()
    application_type = args.get("application_type")
    if not order_id:
        return _reject("args_schema", "缺少订单号", checks=checks)
    if not reason or len(reason) > 500:
        return _reject(
            "args_schema",
            "退款原因不能为空且不超过 500 字",
            checks=checks,
        )
    if application_type not in _ALLOWED_APPLICATION_TYPES:
        return _reject(
            "args_schema", "不支持的售后类型", checks=checks
        )
    passed("args_schema")

    # ④ 订单归属：
    # - java：用用户 Java token 调权威层，归属由 Java 校验；
    # - local：演示 SQLite，不存在与不属于当前用户返回同一错误。
    if order_backend == "java":
        if not user_token:
            return _reject(
                "order_ownership",
                "用户未登录 Java，无法校验订单归属",
                checks=checks,
            )
        try:
            java_order = await java_api_client.get_order(
                order_id, user_token=user_token
            )
        except JavaApiError as exc:
            return _reject(
                "order_ownership", exc.user_message, checks=checks
            )
        passed("order_ownership")
        order = {
            "order_id": str(java_order.get("orderId") or order_id),
            "status": java_order.get("status"),
            "amount_cents": java_order.get("amount"),
            "delivered_at": java_order.get("payTime")
            or java_order.get("createdAt"),
            "product_type": "normal",
            "product": (
                f"券 {java_order.get('voucherId')}"
                if java_order.get("voucherId")
                else "Java 订单"
            ),
            "refundable": java_order.get("refundable"),
            "refund_blocked_reason": java_order.get(
                "refundBlockedReason"
            ),
            "refund_deadline": java_order.get("refundDeadline"),
            "java_order": java_order,
        }
        if not java_order.get("refundable"):
            return _reject(
                "policy_rule",
                _refund_blocked_message(
                    java_order.get("refundBlockedReason")
                ),
                checks=checks,
                order=order,
            )
    else:
        order = get_order(user_id, order_id)
        if not order or order.get("error"):
            return _reject(
                "order_ownership",
                "订单不存在或无权访问",
                checks=checks,
            )
        passed("order_ownership")

    # ⑤ 金额上限
    amount = order.get("amount_cents")
    if isinstance(amount, int) and amount > MAX_REFUND_AMOUNT_CENTS:
        return _reject(
            "amount_limit",
            f"退款金额超过单笔上限（{MAX_REFUND_AMOUNT_CENTS / 100:.2f} 元）",
            checks=checks,
            order=order,
        )
    passed("amount_limit")

    # ⑥ 政策数字规则（7 天窗/质量问题），与 Java 侧超窗校验同规则
    signed_at = _parse_datetime(order.get("delivered_at"))
    policy = check_refund_eligibility(
        application_type or None,
        order.get("product_type"),
        signed_at,
        now,
    )
    if policy.action == "reject":
        return _reject(
            "policy_rule",
            policy.reason,
            checks=checks,
            order=order,
        )
    passed("policy_rule")

    # ⑦ 同一订单 24h 防重复提案
    if has_recent_refund_proposal(
        order_id, user_id, hours=DUPLICATE_WINDOW_HOURS
    ):
        return _reject(
            "duplicate_proposal",
            f"{DUPLICATE_WINDOW_HOURS} 小时内该订单已有退款提案，请查看原申请",
            checks=checks,
            order=order,
        )
    passed("duplicate_proposal")

    # ⑧ 风险分级：退款/取消订单都是高风险，必须 HITL
    risk_level = "high" if proposal.tool in WRITE_TOOLS else "medium"
    passed("risk_level")
    return GuardrailDecision(
        allowed=True,
        risk_level=risk_level,
        reason="校验通过，进入人工确认",
        policy_ref=policy.policy_ref,
        order=order,
        checks=checks,
    )
