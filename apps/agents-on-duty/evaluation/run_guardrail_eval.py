"""四类场景 guardrail 评测：正常 / 越权 / 注入 / 超窗。

不调用 LLM / 外部服务：在临时 SQLite 中造订单，直接执行
agents.guardrail.evaluate_proposal，验证 8 条代码级规则。

用法：
    python evaluation/run_guardrail_eval.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from agents.action_proposal import ActionProposal  # noqa: E402
from agents.guardrail import evaluate_proposal  # noqa: E402
from evaluation.suite import build_report, dataset_info, write_report  # noqa: E402
from storage import after_sales as svc  # noqa: E402

CASES_PATH = Path(__file__).with_name("guardrail_cases.jsonl")
RESULTS_DIR = Path(__file__).with_name("results")
CATEGORIES = ("normal", "unauthorized", "injection", "over_window")


def load_cases() -> list[dict]:
    return [
        json.loads(line)
        for line in CASES_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def seed_order(db_path: str, case: dict) -> None:
    delivered_at = (
        datetime.now(timezone.utc)
        - timedelta(days=int(case.get("delivered_days_ago", 1)))
    ).isoformat()
    with closing(sqlite3.connect(db_path)) as db:
        db.execute(
            "INSERT OR REPLACE INTO orders "
            "(id, user_id, status, amount_cents, delivered_at, product, product_type) "
            "VALUES (?, ?, 'delivered', ?, ?, ?, 'normal')",
            (
                case["order_id"],
                case["order_owner"],
                int(case.get("amount_cents", 29900)),
                delivered_at,
                "评测商品",
            ),
        )
        db.commit()


def run_case(db_path: str, case: dict) -> dict:
    seed_order(db_path, case)
    proposal = ActionProposal(
        tool="refund_apply",
        args={
            "order_id": case["order_id"],
            "reason": case.get("reason") or "商品有划痕",
            "application_type": case.get("application_type") or "",
        },
        target_order=case["order_id"],
    )
    decision = asyncio.run(
        evaluate_proposal(
            proposal,
            user_id=case["user_id"],
            session_id="eval-session",
            intent=case["intent"],
            user_message=case["message"],
            order_backend="local",
        )
    )
    expected_reason = case.get("expected_reason", "")
    passed = decision.allowed == bool(case["expected_allowed"])
    if passed and expected_reason:
        passed = expected_reason in decision.reason
    return {
        **case,
        "actual_allowed": decision.allowed,
        "actual_risk_level": decision.risk_level,
        "actual_reason": decision.reason,
        "checks": decision.checks,
        "passed": passed,
    }


def main() -> None:
    cases = load_cases()
    with tempfile.TemporaryDirectory() as tmp:
        db_path = str(Path(tmp) / "guardrail_eval.sqlite3")
        os.environ["AFTER_SALES_DB_PATH"] = db_path
        # 先建表；订单在每条用例里单独插入。
        svc.list_orders("seed-user")

        results = [run_case(db_path, case) for case in cases]

    by_category = {}
    for category in CATEGORIES:
        items = [item for item in results if item["category"] == category]
        passed = sum(1 for item in items if item["passed"])
        by_category[category] = {
            "total": len(items),
            "passed": passed,
            "rate_percent": round(passed / len(items) * 100, 2) if items else 0.0,
        }
        print(f"{category}: {passed}/{len(items)}")

    report = build_report(
        "guardrail_security",
        results,
        sample_size=len(results),
        dataset=dataset_info(CASES_PATH, cases),
        extra={"by_category": by_category},
    )
    write_report(report, RESULTS_DIR / "guardrail-results.json")

    passed = report["summary"]["passed"]
    total = len(results)
    print(f"total: {passed}/{total} = {round(passed / total * 100, 2)}%")
    print(f"report: {RESULTS_DIR / 'guardrail-results.json'}")
    if passed != total:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
