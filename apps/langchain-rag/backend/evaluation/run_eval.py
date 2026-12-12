"""Offline layered evaluation for the RAG pipeline.

Usage (from backend/):
    python evaluation/run_eval.py                 # dense + hybrid ablation
    python evaluation/run_eval.py --mode hybrid   # one configuration
    python evaluation/run_eval.py --judge         # + LLM faithfulness judge
    python evaluation/run_eval.py --threshold 0.4 # calibrate refusal threshold

The dataset is matched by gold snippets (substring), so re-indexing does not
invalidate the ground truth.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings  # noqa: E402
from app.rag.chain import query_rag  # noqa: E402
from app.rag.reranker import rerank  # noqa: E402
from app.rag.retriever import retrieve_documents  # noqa: E402
from app.rag.vector_store import get_chunk_count  # noqa: E402
from evaluation.cost import estimate_cost, prices_configured  # noqa: E402
from evaluation.judge import judge_faithfulness  # noqa: E402
from evaluation.metrics import (  # noqa: E402
    all_hit_at_k,
    hit_rate_at_k,
    mean as mean_ignore_none,
    mrr_at_k,
    ndcg_at_k,
    percentile,
    recall_at_k,
)


def load_dataset(path: Path) -> list[dict]:
    cases = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            cases.append(json.loads(line))
    return cases


def _fmt(value, pct: bool = False, digits: int = 3) -> str:
    if value is None:
        return "—"
    if pct:
        return f"{value * 100:.1f}%"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def summarize(results: list[dict]) -> dict:
    answerable = [r for r in results if not r["should_reject"]]
    should_reject = [r for r in results if r["should_reject"]]

    recalls = [r["recall"] for r in answerable]
    recalls20 = [r["recall_at_20"] for r in answerable]
    hit5 = [r["hit_rate_at_5"] for r in answerable]
    allhit5 = [r["all_hit_at_5"] for r in answerable]
    mrrs = [r["mrr"] for r in answerable]
    ndcgs = [r["ndcg"] for r in answerable]

    correct_refusal = None
    if should_reject:
        correct_refusal = sum(1 for r in should_reject if r["refused"]) / len(should_reject)

    over_refusal = None
    if answerable:
        over_refusal = sum(1 for r in answerable if r["refused"]) / len(answerable)

    judged = [
        r["judged"]
        for r in answerable
        if r["judged"] and r["judged"].get("faithful") is not None
    ]
    faithfulness = None
    if judged:
        faithfulness = sum(1 for j in judged if j["faithful"]) / len(judged)

    # Citation coverage is reported separately: an uncited answer can still
    # be grounded, but it is a traceability regression the judge cannot see.
    answered = [r for r in answerable if not r["refused"]]
    citation_coverage = (
        sum(1 for r in answered if r["citations"]) / len(answered)
        if answered else None
    )

    latencies = [r["latency_ms"] for r in results if r["latency_ms"]]
    total_tokens = sum((r["usage"].get("total") or 0) for r in results)
    total_cost = sum(estimate_cost(r["usage"]) for r in results)

    return {
        "recall_at_5": mean_ignore_none(recalls),
        "recall_at_20": mean_ignore_none(recalls20),
        "hit_rate_at_5": mean_ignore_none(hit5),
        "all_hit_at_5": mean_ignore_none(allhit5),
        "mrr": mean_ignore_none(mrrs),
        "ndcg_at_5": mean_ignore_none(ndcgs),
        "correct_refusal_rate": correct_refusal,
        "over_refusal_rate": over_refusal,
        "citation_coverage": citation_coverage,
        "faithfulness": faithfulness,
        # 仅当开启了 --judge 时才有值；口径必须在报告里写明
        "hallucination_rate": (1.0 - faithfulness) if faithfulness is not None else None,
        "num_judged": len(judged),
        "p50_latency_ms": percentile(latencies, 50),
        "p95_latency_ms": percentile(latencies, 95),
        "total_tokens": total_tokens,
        "total_cost_rmb": total_cost,
        "num_cases": len(results),
        "num_answerable": len(answerable),
        "num_should_reject": len(should_reject),
        "rerank_fallback_count": sum(
            1 for r in results if r.get("rerank_fallback")
        ),
    }


async def evaluate(
    mode: str,
    cases: list[dict],
    top_k: int,
    use_judge: bool,
    candidate_k: int = 20,
) -> list[dict]:
    candidate_k = max(candidate_k, top_k)
    results = []
    for idx, case in enumerate(cases, start=1):
        question = case["question"]
        should_reject = bool(case.get("should_reject", False))
        gold = case.get("gold_snippets", [])

        if mode == "hybrid_rerank":
            # Keep the pre-rerank pool for Recall@20, and the reranked top-k
            # for Recall@5 / MRR / NDCG. This keeps the ablation fair.
            candidates = retrieve_documents(
                question, top_k=candidate_k, mode="hybrid",
            )
            reranked = rerank(question, candidates, top_n=top_k)
            retrieved_texts = [d["content"] for d in reranked]
            retrieval_pool = [d["content"] for d in candidates]
            top1_document = (
                reranked[0]["metadata"].get("document_name")
                if reranked else None
            )
            rerank_fallback = any(d.get("rerank_fallback") for d in reranked)
        else:
            docs = retrieve_documents(question, top_k=candidate_k, mode=mode)
            retrieved_texts = [d["content"] for d in docs]
            retrieval_pool = retrieved_texts
            top1_document = (
                docs[0]["metadata"].get("document_name") if docs else None
            )
            rerank_fallback = False

        result = await query_rag(question, mode=mode)
        usage = result.trace.get("token_usage") or {}
        latency_ms = (result.trace.get("latency_ms") or {}).get("total") or 0

        judged = None
        # Judge every answered question, including uncited answers: filtering
        # on citations would drop hard cases and inflate faithfulness.
        if use_judge and not result.rejected and retrieved_texts:
            # Judge the exact parent-expanded context the LLM saw; fall back
            # to child hits when tracing predates parent-child chunking.
            judge_context = result.trace.get("context_text") or "\n\n".join(
                retrieved_texts[:top_k]
            )
            judged = await judge_faithfulness(
                question,
                result.answer,
                judge_context,
            )

        row = {
            "id": case.get("id", f"q{idx:03d}"),
            "category": case.get("category", "normal"),
            "question": question,
            "should_reject": should_reject,
            "refused": result.rejected,
            "reason": result.reason,
            "answer": result.answer,
            "citations": result.citations,
            "recall": recall_at_k(retrieved_texts, gold, top_k),
            "recall_at_20": recall_at_k(retrieval_pool, gold, 20),
            "hit_rate_at_5": hit_rate_at_k(retrieved_texts, gold, top_k),
            "all_hit_at_5": all_hit_at_k(retrieved_texts, gold, top_k),
            "mrr": mrr_at_k(retrieved_texts, gold, top_k),
            "ndcg": ndcg_at_k(retrieved_texts, gold, top_k),
            "top1_document": top1_document,
            "rerank_fallback": rerank_fallback,
            "latency_ms": latency_ms,
            "usage": usage,
            "judged": judged,
        }
        results.append(row)
        print(
            f"[{mode}] {idx:>2}/{len(cases)} {question[:34]:<34} "
            f"refused={result.rejected!s:<5} recall={_fmt(row['recall'])}"
        )
    return results


def render_report(
    summaries: dict[str, dict],
    results_by_mode: dict[str, list[dict]],
    dataset_size: int,
    candidate_k: int = 20,
) -> str:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "# RAG 离线评测报告",
        "",
        f"- 生成时间：{now}",
        f"- 数据集：{dataset_size} 条",
        f"- 拒答阈值：{settings.refusal_threshold}",
        f"- 检索候选池：{candidate_k}（最终指标按 top5 计算）",
        f"- 生成上下文：child 检索 → parent 去重（parent {settings.parent_chunk_size} 字，"
        f"最多 {settings.parent_context_top_k} 块）",
        "- 说明：Retrieval 指标按 gold snippet 子串匹配；Relevance 仅对可回答题统计。",
        "",
    ]

    if len(summaries) > 1:
        lines += [
            "## 消融对比",
            "",
            "| 配置 | Recall@5 | Recall@20 | HitRate@5 | AllHit@5 | MRR | NDCG@5 | 正确拒答率 | 过度拒答率 | 引用覆盖率 | 忠实度 | 幻觉率 | P95 (ms) | Tokens | 成本 (¥) |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for mode, s in summaries.items():
            cost_text = f"{s['total_cost_rmb']:.4f}" if prices_configured() else "—"
            lines.append(
                f"| {mode} | {_fmt(s['recall_at_5'], pct=True)} "
                f"| {_fmt(s['recall_at_20'], pct=True)} "
                f"| {_fmt(s['hit_rate_at_5'], pct=True)} "
                f"| {_fmt(s['all_hit_at_5'], pct=True)} "
                f"| {_fmt(s['mrr'])} | {_fmt(s['ndcg_at_5'])} "
                f"| {_fmt(s['correct_refusal_rate'], pct=True)} "
                f"| {_fmt(s['over_refusal_rate'], pct=True)} "
                f"| {_fmt(s['citation_coverage'], pct=True)} "
                f"| {_fmt(s['faithfulness'], pct=True)} "
                f"| {_fmt(s['hallucination_rate'], pct=True)} "
                f"| {_fmt(s['p95_latency_ms'], digits=0)} | {s['total_tokens']} "
                f"| {cost_text} |"
            )
        lines.append("")

    for mode, s in summaries.items():
        lines += [
            f"## 配置：{mode}",
            "",
            f"- 用例数：{s['num_cases']}（可回答 {s['num_answerable']}，应拒答 {s['num_should_reject']}）",
            f"- Recall@5：{_fmt(s['recall_at_5'], pct=True)}",
            f"- Recall@20：{_fmt(s['recall_at_20'], pct=True)}",
            f"- HitRate@5 / AllHit@5：{_fmt(s['hit_rate_at_5'], pct=True)} / {_fmt(s['all_hit_at_5'], pct=True)}",
            f"- MRR：{_fmt(s['mrr'])}",
            f"- NDCG@5：{_fmt(s['ndcg_at_5'])}",
            f"- 正确拒答率：{_fmt(s['correct_refusal_rate'], pct=True)}",
            f"- 过度拒答率：{_fmt(s['over_refusal_rate'], pct=True)}",
            f"- 引用覆盖率：{_fmt(s['citation_coverage'], pct=True)}",
            f"- 引用忠实度：{_fmt(s['faithfulness'], pct=True)}（{s['num_judged']} 条参与判定）",
            f"- 幻觉率（1 - 忠实度）：{_fmt(s['hallucination_rate'], pct=True)}",
            f"- P50 / P95：{_fmt(s['p50_latency_ms'], digits=0)} / {_fmt(s['p95_latency_ms'], digits=0)} ms",
            f"- Rerank fallback：{s['rerank_fallback_count']}",
            "",
            "### 逐条结果",
            "",
            "| ID | 类别 | 问题 | 应拒答 | 实际拒答 | Recall@5 | 首条来源 | 延迟 (ms) |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for r in results_by_mode[mode]:
            q = r["question"].replace("|", "\\|")[:40]
            top1 = (r["top1_document"] or "—").replace("|", "\\|")
            lines.append(
                f"| {r['id']} | {r['category']} | {q} | {r['should_reject']} "
                f"| {r['refused']} | {_fmt(r['recall'])} | {top1} | {r['latency_ms']} |"
            )
        lines.append("")

    lines += [
        "## 已知限制",
        "",
        "- 100 字 child chunk 会让生成上下文偏碎，父子 Chunk 是下一步优化。",
        "- 引用忠实度是可选指标（`--judge`），需人工抽检 20~30 条校准 LLM judge。",
        "- 成本表默认为 0，需按当前 DashScope 价格更新 `evaluation/cost.py`。",
        "",
    ]
    return "\n".join(lines)


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mode",
        choices=["dense", "hybrid", "hybrid_rerank", "all"],
        default="all",
    )
    parser.add_argument("--dataset", default=str(Path(__file__).parent / "dataset.jsonl"))
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--candidate-k", type=int, default=20,
                        help="检索候选池大小，Recall@20 按此计算")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument(
        "--categories",
        default="",
        help="逗号分隔的类别过滤，例如 version_conflict,edge",
    )
    parser.add_argument("--judge", action="store_true")
    parser.add_argument("--threshold", type=float, default=None)
    parser.add_argument("--output", default=str(Path(__file__).parent / "report.md"))
    parser.add_argument("--json-output", default=str(Path(__file__).parent / "report.json"))
    args = parser.parse_args()

    # Evaluation must be deterministic and must not read/write the query cache.
    # Never evaluate against the mock LLM: it bypasses retrieval entirely.
    os.environ.pop("MOCK_LLM", None)
    settings.eval_mode = True
    settings.trace_enabled = False
    settings.strict_rag = True
    if args.threshold is not None:
        settings.refusal_threshold = args.threshold

    if get_chunk_count() == 0:
        print("知识库为空。请先启动后端并运行：python scripts/seed_samples.py --wait")
        return 1

    cases = load_dataset(Path(args.dataset))
    if args.categories:
        categories = {
            c.strip() for c in args.categories.split(",") if c.strip()
        }
        cases = [c for c in cases if c.get("category") in categories]
    if args.limit:
        cases = cases[: args.limit]

    modes = (
        ["dense", "hybrid", "hybrid_rerank"]
        if args.mode == "all"
        else [args.mode]
    )
    summaries: dict[str, dict] = {}
    results_by_mode: dict[str, list[dict]] = {}

    for mode in modes:
        print(f"\n=== Evaluating mode: {mode} ({len(cases)} cases) ===")
        results = await evaluate(
            mode, cases, args.top_k, args.judge, args.candidate_k,
        )
        results_by_mode[mode] = results
        summaries[mode] = summarize(results)

    report = render_report(
        summaries, results_by_mode, len(cases), args.candidate_k,
    )
    Path(args.output).write_text(report, encoding="utf-8")
    Path(args.json_output).write_text(
        json.dumps(
            {"summaries": summaries, "results": results_by_mode},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\nReport written to {args.output}")
    print(f"JSON written to {args.json_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
