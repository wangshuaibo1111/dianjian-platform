"""端到端冒烟：客户申请退款 → 客服审批 → Java 退款。

两个演示账号：
- 客户：默认 13900000001（role=user），查订单/问知识/申请退款；
- 客服：默认 13900000002（role=agent），审批客户的退款。

前置：
- dianjian 运行在 8081（服务令牌/确认密钥与下面一致）；
- Agent 运行在 8000，ORDER_BACKEND=java、JAVA_EXECUTION_ENABLED=true；
- dianjian MySQL 暴露在 127.0.0.1:3307（root/root）。

用法：
    conda run -n actiongate python scripts/e2e_smoke.py
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

# 以 scripts/ 运行时，把项目根目录加入 sys.path，才能 import auth/storage。
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import httpx
import pymysql

AGENT_URL = os.getenv("E2E_AGENT_URL", "http://127.0.0.1:8000")
# 客户与客服必须是两个账号：客户申请，客服审批（职责分离）。
CUSTOMER_PHONE = os.getenv(
    "E2E_CUSTOMER_PHONE", os.getenv("E2E_PHONE", "13900000001")
)
AGENT_PHONE = os.getenv("E2E_AGENT_PHONE", "13900000002")
ADMIN_PHONE = os.getenv("E2E_ADMIN_PHONE", "13800138000")
ORDER_ID = int(os.getenv("E2E_ORDER_ID", "900000000001"))
MYSQL = {
    "host": os.getenv("E2E_MYSQL_HOST", "127.0.0.1"),
    "port": int(os.getenv("E2E_MYSQL_PORT", "3307")),
    "user": os.getenv("E2E_MYSQL_USER", "root"),
    "password": os.getenv("E2E_MYSQL_PASSWORD", "root"),
    "database": os.getenv("E2E_MYSQL_DATABASE", "dianjian"),
    "charset": "utf8mb4",
    "autocommit": True,
}

# 必须在 import auth.database 之前设置，保证与运行中的 Agent 用同一个库。
os.environ.setdefault("AUTH_DATABASE_PATH", "data/e2e_app.db")

# local = 宿主机直接运行 Agent；docker = portfolio-demo compose 中的 agent 容器。
PROMOTE_MODE = os.getenv("E2E_PROMOTE_MODE", "local").strip().lower()
COMPOSE_FILE = os.getenv(
    "E2E_COMPOSE_FILE", "D:/Code/portfolio-demo/docker-compose.yml"
)
COMPOSE_ENV = os.getenv(
    "E2E_COMPOSE_ENV", "D:/Code/portfolio-demo/.env"
)


def _seed_java_order(java_user_id: int) -> None:
    conn = pymysql.connect(**MYSQL)
    try:
        with conn.cursor() as cur:
            # 演示用户可能已有同券订单（uk_user_voucher），先清掉再重建。
            cur.execute(
                "DELETE FROM tb_order_logistics WHERE order_id IN "
                "(SELECT id FROM tb_voucher_order WHERE user_id = %s)",
                (java_user_id,),
            )
            cur.execute(
                "DELETE FROM tb_voucher_order WHERE user_id = %s",
                (java_user_id,),
            )
            cur.execute(
                "DELETE FROM tb_order_logistics WHERE order_id = %s",
                (ORDER_ID,),
            )
            cur.execute(
                "DELETE FROM tb_voucher_order WHERE id = %s", (ORDER_ID,)
            )
            cur.execute(
                "INSERT INTO tb_voucher_order "
                "(id, user_id, voucher_id, pay_type, status, create_time, pay_time) "
                "VALUES (%s, %s, 1, 1, 2, NOW(), NOW())",
                (ORDER_ID, java_user_id),
            )
            cur.execute(
                "INSERT INTO tb_order_logistics "
                "(order_id, carrier, tracking_no, status, promised_date) "
                "VALUES (%s, 'SF', %s, 'IN_TRANSIT', "
                "DATE_ADD(CURDATE(), INTERVAL 2 DAY))",
                (ORDER_ID, f"SF{ORDER_ID}"),
            )
    finally:
        conn.close()


def _final_java_state(refund_id: str) -> tuple:
    conn = pymysql.connect(**MYSQL)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT status FROM tb_voucher_order WHERE id = %s",
                (ORDER_ID,),
            )
            order_row = cur.fetchone()
            cur.execute(
                "SELECT status FROM tb_agent_refund WHERE id = %s",
                (refund_id,),
            )
            refund_row = cur.fetchone()
        return order_row, refund_row
    finally:
        conn.close()


def _login(client: httpx.Client, phone: str) -> dict:
    response = client.post(
        "/api/auth/unified/send-code", json={"phone": phone}
    )
    response.raise_for_status()
    code = response.json().get("demo_code")
    if not code:
        raise SystemExit(
            "demo_code 为空：检查 UNIFIED_LOGIN_DEMO 与 DIANJIAN_REDIS_URL"
        )
    response = client.post(
        "/api/auth/unified/login", json={"phone": phone, "code": code}
    )
    response.raise_for_status()
    return response.json()


def main() -> None:
    with httpx.Client(base_url=AGENT_URL, timeout=180) as client:
        # 1. 客户登录
        customer_login = _login(client, CUSTOMER_PHONE)
        customer_token = customer_login["access_token"]
        customer = customer_login["user"]
        customer_headers = {
            "Authorization": f"Bearer {customer_token}"
        }
        java_user_id = int(customer["external_id"].split(":")[1])
        print(
            f"[1] customer login OK user={customer['username']} "
            f"role={customer.get('role')} java_user_id={java_user_id}"
        )

        # 1b. 客服登录（独立账号，role 稍后设为 agent）
        agent_login = _login(client, AGENT_PHONE)
        agent = agent_login["user"]
        agent_headers = {
            "Authorization": f"Bearer {agent_login['access_token']}"
        }
        print(
            f"[1b] agent login OK user={agent['username']} "
            f"role={agent.get('role')}"
        )

        # 2. 在 Java 权威层造一条 PAID 订单 + 物流
        _seed_java_order(java_user_id)
        print(f"[2] java order seeded order_id={ORDER_ID}")

        # 3. 聊天查订单（ORDER_BACKEND=java → Java /api/agent/orders）
        session_id = f"e2e-{int(time.time())}"
        response = client.post(
            "/api/chat",
            headers=customer_headers,
            json={"message": "查询我的订单", "session_id": session_id},
        )
        response.raise_for_status()
        chat = response.json()
        print(
            f"[3] order chat intent={chat.get('intent')} "
            f"cards={len(chat.get('order_cards') or [])}"
        )

        # 3b. 知识问答（KNOWLEDGE_BACKEND=remote → 项目二 /api/search）
        response = client.post(
            "/api/chat",
            headers=customer_headers,
            json={
                "message": "生鲜商品可以无理由退款吗？",
                "session_id": session_id,
            },
        )
        response.raise_for_status()
        knowledge_chat = response.json()
        print(
            f"[3b] knowledge intent={knowledge_chat.get('intent')} "
            f"decision={knowledge_chat.get('knowledge_decision')} "
            f"response={str(knowledge_chat.get('response'))[:80]}"
        )

        # 4. 聊天申请退款 → ActionProposal → guardrail → HITL 暂停
        response = client.post(
            "/api/chat",
            headers=customer_headers,
            json={
                "message": (
                    f"我要申请退款，订单号 {ORDER_ID}，商品有质量问题"
                ),
                "session_id": session_id,
            },
        )
        response.raise_for_status()
        chat = response.json()
        print(
            f"[4] refund chat intent={chat.get('intent')} "
            f"awaiting_human={chat.get('awaiting_human')} "
            f"response={chat.get('response')[:80]}"
        )
        if not chat.get("awaiting_human"):
            raise SystemExit(f"未进入 HITL：{chat}")

        # 5. 把客服账号设为 role=agent（客户仍是普通用户）
        if PROMOTE_MODE == "docker":
            code = (
                "from auth.database import init_database, set_user_role; "
                "init_database(); "
                f"set_user_role({agent['username']!r}, 'agent', "
                "actor_id='e2e'); "
                "print('agent role set')"
            )
            subprocess.run(
                [
                    "docker", "compose", "--env-file", COMPOSE_ENV,
                    "-f", COMPOSE_FILE, "exec", "-T", "agent",
                    "python", "-c", code,
                ],
                check=True,
            )
        else:
            from auth.database import set_user_role

            set_user_role(agent["username"], "agent", actor_id="e2e")
        print("[5] agent role granted to the support account")

        # 6. 客户不能自己审批（角色不足 403），客服可以审批
        refunds = client.get(
            "/api/refunds", headers=customer_headers
        ).json()["refunds"]
        pending = [
            item
            for item in refunds
            if item.get("status") == "pending_review"
            and str(item.get("order_id")) == str(ORDER_ID)
        ]
        if not pending:
            raise SystemExit(f"没有待审核提案：{refunds}")
        refund_id = pending[0]["id"]
        decision_url = f"/api/workbench/refunds/{refund_id}/decision"

        # 6b. 平台管理型：管理员看管理后台/系统运维，但不进入客服个案工作台
        admin_login = _login(client, ADMIN_PHONE)
        admin = admin_login["user"]
        admin_headers = {
            "Authorization": f"Bearer {admin_login['access_token']}"
        }
        if admin.get("role") == "admin":
            admin_view = client.get(
                "/api/workbench/refunds", headers=admin_headers
            )
            print(f"[6b] admin workbench denied status={admin_view.status_code}")
            if admin_view.status_code != 403:
                raise SystemExit("管理员不应进入客服工作台")
            admin_overview = client.get(
                "/api/admin/overview", headers=admin_headers
            )
            print(
                f"[6c] admin overview status={admin_overview.status_code}"
            )
            if admin_overview.status_code != 200:
                raise SystemExit("管理员应能查看管理后台概览")
            admin_ops = client.get("/api/tools", headers=admin_headers)
            print(f"[6d] admin ops status={admin_ops.status_code}")
            if admin_ops.status_code != 200:
                raise SystemExit("管理员应能查看系统运维信息")
            admin_attempt = client.post(
                decision_url,
                headers=admin_headers,
                json={"action": "approve", "note": "管理员审批"},
            )
            print(
                f"[6e] admin approve rejected status="
                f"{admin_attempt.status_code}"
            )
            if admin_attempt.status_code != 403:
                raise SystemExit("管理员不应能审批退款")
        else:
            print(
                f"[6b] admin account role={admin.get('role')}，跳过管理员校验"
            )

        customer_attempt = client.post(
            decision_url,
            headers=customer_headers,
            json={"action": "approve", "note": "客户自己批"},
        )
        print(
            f"[6a] customer approve rejected status="
            f"{customer_attempt.status_code}"
        )
        if customer_attempt.status_code != 403:
            raise SystemExit("普通用户不应能调用审批接口")

        response = client.post(
            decision_url,
            headers=agent_headers,
            json={"action": "approve", "note": "e2e"},
        )
        response.raise_for_status()
        decision = response.json()
        print(
            f"[6] approve resumed={decision.get('resumed')} "
            f"error={decision.get('resume_error')!r} "
            f"agent_response={decision.get('agent_response')[:120]!r}"
        )
        if decision.get("resume_error"):
            raise SystemExit(f"Java 执行失败：{decision['resume_error']}")

        refunds = client.get(
            "/api/refunds", headers=customer_headers
        ).json()["refunds"]
        refund = next(item for item in refunds if item["id"] == refund_id)
        print(
            f"[7] proposal status={refund.get('status')} "
            f"java_refund_id={refund.get('java_refund_id')} "
            f"java_status={refund.get('java_status')}"
        )
        if not refund.get("java_refund_id"):
            raise SystemExit("Java 退款单号为空")

        # 7. 等待 Java 定时任务把退款置为 REFUNDED（默认 60s + 扫描 10s）
        print("[8] waiting 70s for Java scheduler...")
        time.sleep(70)
        order_row, refund_row = _final_java_state(
            str(refund["java_refund_id"])
        )
        print(f"[9] final java state order={order_row} refund={refund_row}")
        if not order_row or order_row[0] != 6:
            raise SystemExit("订单未变为已退款")

        # 10. 客户侧退款列表应刷新为权威层最新状态
        refunds = client.get(
            "/api/refunds", headers=customer_headers
        ).json()["refunds"]
        refreshed = next(item for item in refunds if item["id"] == refund_id)
        print(f"[10] customer view java_status={refreshed.get('java_status')}")
        if refreshed.get("java_status") != "REFUNDED":
            raise SystemExit("客户侧退款状态未刷新为 REFUNDED")
        print("E2E_OK")


if __name__ == "__main__":
    main()
