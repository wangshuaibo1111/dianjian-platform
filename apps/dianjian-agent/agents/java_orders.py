"""ORDER_BACKEND 开关与 Java 订单字段归一化。

api.main（统一门户订单页）与 agents.ticket_handler（聊天工具）共用，
避免两处各写一份字段映射。
"""

from __future__ import annotations

import os


def order_backend() -> str:
    """local = 本地演示 SQLite；java = dianjian 权威层。"""
    return os.getenv("ORDER_BACKEND", "local").strip().lower()


def normalize_java_order(order: dict) -> dict:
    """把 Java AgentOrderVO 映射成 Agent / 前端现有字段。"""
    return {
        "order_id": str(order.get("orderId") or ""),
        "status": str(order.get("status") or "").lower(),
        "amount_cents": order.get("amount"),
        "product": (
            order.get("voucherTitle")
            or (
                f"券 {order.get('voucherId')}"
                if order.get("voucherId")
                else "Java 订单"
            )
        ),
        "product_type": "normal",
        "delivered_at": order.get("payTime") or order.get("createdAt"),
        "refundable": order.get("refundable"),
        "refund_blocked_reason": order.get("refundBlockedReason"),
        "refund_deadline": order.get("refundDeadline"),
        "refund_id": order.get("refundId"),
        "refund_status": order.get("refundStatus"),
    }
