#!/usr/bin/env python3
"""店见三项目联动 E2E 验收脚本（私有演示环境使用）。

用法：
  python acceptance/run_e2e.py
  E2E_JAVA_URL=http://localhost:8082 E2E_AGENT_URL=http://localhost:8000 \
  E2E_SUPPORT_PHONE=13900000002 E2E_ADMIN_PHONE=13800138000 \
  python acceptance/run_e2e.py

前置条件：
- 七容器已启动；
- 演示登录已开启（DEMO_LOGIN_ENABLED/UNIFIED_LOGIN_DEMO）；
- 演示秒杀券 900000000001 有库存。

脚本会在演示库创建一条测试订单/退款，不会自动删除。
"""
from __future__ import annotations

import os
import sys
import time
import uuid

import httpx

JAVA = os.getenv("E2E_JAVA_URL", "http://localhost:8082").rstrip("/")
AGENT = os.getenv("E2E_AGENT_URL", "http://localhost:8000").rstrip("/")
SUPPORT_PHONE = os.getenv("E2E_SUPPORT_PHONE", "13900000002")
ADMIN_PHONE = os.getenv("E2E_ADMIN_PHONE", "13800138000")
VOUCHER_ID = os.getenv("E2E_VOUCHER_ID", "900000000001")
CUSTOMER_PHONE = os.getenv("E2E_PHONE") or ("139" + str(int(time.time()) % 100000000).zfill(8))

results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


def client(base: str | None = None) -> httpx.Client:
    return httpx.Client(base_url=base or "", timeout=30.0, trust_env=False, follow_redirects=False)


def java_code(c: httpx.Client, phone: str) -> str:
    r = c.post("/api/user/code", params={"phone": phone})
    check("Java 发送验证码", r.status_code == 200 and r.json().get("success") is True, r.text[:120])
    r = c.get("/api/user/code/demo", params={"phone": phone})
    code = (r.json().get("data") or {}).get("code", "")
    check("读取演示验证码", bool(code), "需要 DEMO_LOGIN_ENABLED=true")
    return code


def agent_login(phone: str, code: str) -> httpx.Client:
    c = client(AGENT)
    r = c.post("/api/auth/unified/login", json={"phone": phone, "code": code})
    check(f"Agent 统一登录 {phone}", r.status_code == 200, r.text[:160])
    return c


def java_login(phone: str, code: str) -> tuple[httpx.Client, str]:
    c = client(JAVA)
    r = c.post("/api/user/login", json={"phone": phone, "code": code})
    data = r.json().get("data") if r.status_code == 200 else None
    check(f"Java 登录 {phone}", r.status_code == 200 and bool(data), r.text[:160])
    return c, data if isinstance(data, str) else ""


def main() -> int:
    print(f"customer={CUSTOMER_PHONE} java={JAVA} agent={AGENT}")
    java = client(JAVA)
    cust_code = java_code(java, CUSTOMER_PHONE)
    if not cust_code:
        return finish()
    java, java_token = java_login(CUSTOMER_PHONE, cust_code)
    if not java_token:
        return finish()
    cust_agent = agent_login(CUSTOMER_PHONE, cust_code)

    # 1) 下秒杀单并支付
    r = java.post(f"/api/voucher-order/seckill/{VOUCHER_ID}", headers={"authorization": java_token})
    check("秒杀下单", r.status_code == 200 and r.json().get("success") is True, r.text[:160])
    order_id = ""
    for _ in range(20):
        r = java.get("/api/voucher-order/list", headers={"authorization": java_token})
        rows = r.json().get("data") or []
        row = next((x for x in rows if str(x.get("voucherId")) == VOUCHER_ID), None)
        if row:
            order_id = str(row["orderId"])
            break
        time.sleep(1)
    check("秒杀订单落库", bool(order_id), order_id or "等待 Stream 超时")
    if not order_id:
        return finish()
    r = java.post(f"/api/voucher-order/pay/{order_id}", headers={"authorization": java_token})
    check("模拟支付", r.status_code == 200 and r.json().get("success") is True, r.text[:160])

    # 2) Agent 提交退款
    key = str(uuid.uuid4())
    r = cust_agent.post(
        AGENT + "/api/refunds",
        headers={"X-Idempotency-Key": key},
        json={"order_id": order_id, "reason": "E2E 验收：商品质量问题", "application_type": "quality_issue"},
    )
    refund = r.json() if r.status_code == 200 else {}
    refund_id = refund.get("id", "")
    check("Agent 提交退款", r.status_code == 200 and bool(refund_id), r.text[:200])

    # 3) 客服登录并批准
    if refund_id:
        support_code = java_code(client(JAVA), SUPPORT_PHONE)
        if support_code:
            support = agent_login(SUPPORT_PHONE, support_code)
            r = support.post(AGENT + f"/api/workbench/refunds/{refund_id}/decision", json={"action": "approve", "note": "E2E 自动验收"})
            check("客服批准退款", r.status_code == 200, r.text[:200])
        else:
            check("客服批准退款", False, "客服验证码未获取，可能触发 60 秒限流")

    # 4) 等待 Java 退款完成
    if order_id:
        deadline = time.time() + 100
        final_status = None
        while time.time() < deadline:
            r = java.get("/api/voucher-order/list", headers={"authorization": java_token})
            row = next((x for x in r.json().get("data") or [] if str(x.get("orderId")) == order_id), None)
            if row:
                final_status = row.get("status")
                if final_status == 6:
                    break
            time.sleep(5)
        check("Java 订单最终已退款", final_status == 6, f"status={final_status}")

    # 5) 权限矩阵
    r = cust_agent.get(AGENT + "/api/workbench/refunds")
    check("客户不能访问客服工作台", r.status_code == 403, f"HTTP {r.status_code}")
    r = cust_agent.get(AGENT + "/api/admin/users")
    check("客户不能访问管理员后台", r.status_code == 403, f"HTTP {r.status_code}")

    # 6) RAG 服务健康
    try:
        rag = client().get(os.getenv("E2E_RAG_URL", "http://localhost:8001") + "/")
        check("RAG 健康", rag.status_code == 200, f"HTTP {rag.status_code}")
    except Exception as exc:  # noqa: BLE001
        check("RAG 健康", False, str(exc))

    return finish()


def finish() -> int:
    failed = [name for name, ok, _ in results if not ok]
    print("\n=== SUMMARY ===")
    print(f"total={len(results)} passed={len(results)-len(failed)} failed={len(failed)}")
    if failed:
        print("failed:", ", ".join(failed))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
