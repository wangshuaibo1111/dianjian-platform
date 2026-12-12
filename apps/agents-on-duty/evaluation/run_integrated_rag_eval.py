"""联调栈 RAG 评测：RAG 服务检索 + Agent 聊天回答。

与 run_rag_eval.py 的区别：
- 不再使用本机 FAISS，而是调用项目二 POST /api/search；
- 使用真实 Agent /api/chat 回答，评测 Java/统一登录联调栈的实际行为；
- 只创建临时本地账号，跑完可由维护脚本清理。
"""

from __future__ import annotations

import json
import math
import os
import sys
import time
import uuid
from pathlib import Path

import httpx

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from evaluation.metrics import score_case  # noqa: E402

API_URL = os.getenv("EVALUATION_API_URL", "http://127.0.0.1:8000")
RAG_URL = os.getenv("EVALUATION_RAG_URL", "http://127.0.0.1:8001")
CASES_PATH = Path(__file__).with_name("rag_cases.jsonl")
RESULTS_DIR = Path(__file__).with_name("results")
ENV_PATH = Path(os.getenv("PORTFOLIO_ENV_PATH", "D:/Code/portfolio-demo/.env"))


def load_cases() -> list[dict]:
    return [
        json.loads(line)
        for line in CASES_PATH.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def read_env_value(path: Path, key: str) -> str:
    if not path.exists():
        return ""
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        if name.strip() == key:
            return value.strip().strip('"').strip("'")
    return ""


def p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, math.ceil(len(ordered) * 0.95) - 1)
    return round(ordered[index], 2)


def main() -> None:
    cases = load_cases()
    service_token = read_env_value(ENV_PATH, "RAG_SERVICE_TOKEN")
    if not service_token:
        raise SystemExit(
            f"RAG_SERVICE_TOKEN 未配置：请检查 {ENV_PATH} 或设置 PORTFOLIO_ENV_PATH"
        )

    results: list[dict] = []
    with httpx.Client(timeout=120, trust_env=False) as client:
        username = f"rag_eval_{uuid.uuid4().hex[:10]}"
        register = client.post(
            f"{API_URL}/api/auth/register",
            json={"username": username, "password": "eval123456"},
        )
        register.raise_for_status()
        token = register.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}

        for case in cases:
            chat_started = time.perf_counter()
            search_started = time.perf_counter()
            search_response = client.post(
                f"{RAG_URL}/api/search",
                headers={
                    "X-Service-Token": service_token,
                    "X-Trace-Id": f"eval-{case['id']}-{uuid.uuid4().hex[:8]}",
                },
                json={
                    "query": case["question"],
                    "top_k": 3,
                    "mode": "hybrid_rerank",
                    "min_score": 0.55,
                    "source_prefixes": ["POL-"],
                },
            )
            search_elapsed = round((time.perf_counter() - search_started) * 1000, 2)
            sources: list[str] = []
            search_data: dict = {}
            if search_response.is_success:
                search_data = search_response.json()
                sources = [str(hit.get("source") or "") for hit in search_data.get("hits", [])]

            chat_response = client.post(
                f"{API_URL}/api/chat",
                headers=headers,
                json={
                    "message": case["question"],
                    "session_id": f"rag-eval-{case['id']}-{uuid.uuid4().hex[:8]}",
                },
            )
            chat_elapsed = round((time.perf_counter() - chat_started) * 1000, 2)
            answer = ""
            data: dict = {}
            if chat_response.is_success:
                data = chat_response.json()
                answer = data.get("response", "")

            metrics = score_case(case, sources, answer, data)
            item = {
                **case,
                "retrieved_sources": sources,
                "rag_status": search_response.status_code,
                "rag_latency_ms": search_elapsed,
                "chat_status": chat_response.status_code,
                "chat_latency_ms": chat_elapsed,
                **metrics,
                "answer": answer,
                "intent": data.get("intent", ""),
                "current_agent": data.get("current_agent", ""),
                "knowledge_decision": data.get("knowledge_decision", ""),
                "handoff_required": data.get("handoff_required", False),
                # 结构化判定：优先看 API 的 decision/handoff_required，
                # 避免答案里出现“建议人工”就误判为转人工。
                "structured_refusal": data.get("knowledge_decision") == "refuse",
                "structured_handoff": bool(data.get("handoff_required")),
            }
            results.append(item)
            print(
                f"{case['id']}: recall={metrics['recall_at_k']} "
                f"citation={metrics['citation_correct']} "
                f"refusal={metrics['refusal_correct']} "
                f"handoff={metrics['handoff_correct']} "
                f"answer={all(k in answer for k in case.get('expected_keywords', []))} "
                f"rag={search_elapsed}ms chat={chat_elapsed}ms"
            )

    total = len(results)

    def rate(key: str) -> float:
        return (
            round(sum(1 for item in results if item.get(key)) / total * 100, 2)
            if total
            else 0.0
        )

    answer_cases = [item for item in results if item["expected_action"] == "answer"]
    refusal_cases = [item for item in results if item["expected_action"] == "refuse"]
    handoff_cases = [item for item in results if item["expected_action"] == "handoff"]

    def structured_rate(cases: list[dict], predicate) -> float:
        if not cases:
            return 0.0
        return round(sum(1 for item in cases if predicate(item)) / len(cases) * 100, 2)

    chat_latencies = [item["chat_latency_ms"] for item in results]
    rag_latencies = [item["rag_latency_ms"] for item in results]
    summary = {
        "metric": "integrated_rag_evaluation",
        "environment": {
            "api_url": API_URL,
            "rag_url": RAG_URL,
            "mode": "hybrid_rerank",
            "min_score": 0.55,
            "top_k": 3,
            "source_prefixes": ["POL-"],
        },
        "total": total,
        "case_mix": {
            "answer": len(answer_cases),
            "refuse": len(refusal_cases),
            "handoff": len(handoff_cases),
        },
        "recall_at_k_percent": rate("recall_at_k"),
        "citation_correct_rate_percent": rate("citation_correct"),
        "citation_full_rate_percent": rate("citation_full"),
        # 旧口径（文本关键词）保留用于对照；新报告优先使用下面的结构化口径。
        "legacy_text_refusal_accuracy_percent": rate("refusal_correct"),
        "legacy_text_handoff_accuracy_percent": rate("handoff_correct"),
        "answer_no_refusal_or_handoff_percent": structured_rate(
            answer_cases,
            lambda item: not item["structured_refusal"]
            and not item["structured_handoff"],
        ),
        "refusal_handled_percent": structured_rate(
            refusal_cases,
            lambda item: item["structured_refusal"] or item["structured_handoff"],
        ),
        "handoff_handled_percent": structured_rate(
            handoff_cases,
            lambda item: item["structured_handoff"] or item["structured_refusal"],
        ),
        "answer_keyword_hit_percent": round(
            sum(
                1
                for item in results
                if all(
                    keyword in item["answer"]
                    for keyword in item.get("expected_keywords", [])
                )
            )
            / total
            * 100,
            2,
        )
        if total
        else 0.0,
        "chat_latency_ms": {
            "avg": round(sum(chat_latencies) / total, 2) if total else 0.0,
            "p95": p95(chat_latencies),
            "max": max(chat_latencies) if chat_latencies else 0.0,
        },
        "rag_latency_ms": {
            "avg": round(sum(rag_latencies) / total, 2) if total else 0.0,
            "p95": p95(rag_latencies),
            "max": max(rag_latencies) if rag_latencies else 0.0,
        },
        "results": results,
    }

    RESULTS_DIR.mkdir(exist_ok=True)
    output_path = RESULTS_DIR / "integrated-rag-results.json"
    output_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print("\n汇总:")
    for key in (
        "recall_at_k_percent",
        "citation_correct_rate_percent",
        "citation_full_rate_percent",
        "answer_keyword_hit_percent",
        "answer_no_refusal_or_handoff_percent",
        "refusal_handled_percent",
        "handoff_handled_percent",
    ):
        print(f"  {key}: {summary[key]}%")
    print(f"  chat latency: {summary['chat_latency_ms']}")
    print(f"  rag latency: {summary['rag_latency_ms']}")
    print(f"详细结果: {output_path}")


if __name__ == "__main__":
    main()
