# RAG 离线评测报告

- 生成时间：2026-11-24 03:04 UTC
- 数据集：5 条
- 拒答阈值：0.5
- 检索候选池：20（最终指标按 top5 计算）
- 说明：Retrieval 指标按 gold snippet 子串匹配；Relevance 仅对可回答题统计。

## 配置：hybrid

- 用例数：5（可回答 5，应拒答 0）
- Recall@5：100.0%
- Recall@20：100.0%
- HitRate@5 / AllHit@5：100.0% / 100.0%
- MRR：0.867
- NDCG@5：0.986
- 正确拒答率：—
- 过度拒答率：0.0%
- 引用忠实度：—
- 幻觉率（1 - 忠实度）：—
- P50 / P95：1040 / 2659 ms

### 逐条结果

| ID | 类别 | 问题 | 应拒答 | 实际拒答 | Recall@5 | 首条来源 | 延迟 (ms) |
|---|---|---|---|---|---|---|---|
| n001 | normal | 退款审核通过后多久到账？ | False | False | 1.000 | refund_policy_cross_border.md | 2659 |
| n002 | normal | 生鲜商品可以无理由退款吗？ | False | False | 1.000 | refund_policy_v2.md | 1040 |
| n003 | normal | 付款后多久发货？ | False | False | 1.000 | logistics_faq.md | 1182 |
| n004 | normal | 普通快递一般几天能到？ | False | False | 1.000 | logistics_faq.md | 929 |
| n005 | normal | 物流停滞超过多久可以联系客服催件？ | False | False | 1.000 | logistics_faq.md | 953 |

## 已知限制

- `version_conflict` 用例需要版本元数据硬过滤（阶段 3）才能稳定通过。
- 引用忠实度是可选指标（`--judge`），需人工抽检 20~30 条校准 LLM judge。
- 成本表默认为 0，需按当前 DashScope 价格更新 `evaluation/cost.py`。
