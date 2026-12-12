# RAG 离线评测报告

- 生成时间：2026-11-24 08:16 UTC
- 数据集：2 条
- 拒答阈值：0.5
- 检索候选池：20（最终指标按 top5 计算）
- 说明：Retrieval 指标按 gold snippet 子串匹配；Relevance 仅对可回答题统计。

## 配置：hybrid_rerank

- 用例数：2（可回答 2，应拒答 0）
- Recall@5：100.0%
- Recall@20：100.0%
- HitRate@5 / AllHit@5：100.0% / 100.0%
- MRR：1.000
- NDCG@5：1.000
- 正确拒答率：—
- 过度拒答率：0.0%
- 引用忠实度：—
- 幻觉率（1 - 忠实度）：—
- P50 / P95：1389 / 3658 ms
- Rerank fallback：0

### 逐条结果

| ID | 类别 | 问题 | 应拒答 | 实际拒答 | Recall@5 | 首条来源 | 延迟 (ms) |
|---|---|---|---|---|---|---|---|
| v001 | version_conflict | 退款申请时效是多久？ | False | False | 1.000 | refund_policy_v2.md | 3658 |
| v002 | version_conflict | 旧版退款政策规定几天内可以退款？ | False | False | 1.000 | refund_policy_v1.md | 1389 |

## 已知限制

- `version_conflict` 用例需要版本元数据硬过滤（阶段 3）才能稳定通过。
- 引用忠实度是可选指标（`--judge`），需人工抽检 20~30 条校准 LLM judge。
- 成本表默认为 0，需按当前 DashScope 价格更新 `evaluation/cost.py`。
