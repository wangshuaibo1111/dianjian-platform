# Hard Benchmark v2 评测集

## 规模

- 100 条：v1 的 60 条 + 新增 40 条
- 可回答 84 条，应拒答 16 条
- 类别：normal 42 / edge 30 / version_conflict 12 / should_refuse 10 / injection 6

## 新增题型

| 类型 | 例子 | 难点 |
|---|---|---|
| 口语化 | “买的东西不想要了，多久内能退？” | 不含“退款申请时效”原词 |
| 实体/数字 | “小米 14 Ultra 多少钱？” | 需要定位商品目录 |
| 多跳 | “质量问题退货，运费谁承担，退款多久到账？” | 需要同一文档多个事实 |
| 否定/例外 | “拆封后的化妆品能退吗？” | 需要“已拆封不支持” |
| 跨境/冷链 | “跨境物流一般几天？” | 与国内物流混淆 |
| 新版本 | “2028 草案规定多久？” | 与 2027 草案/当前版本区分 |

## 数据格式

```json
{
  "id": "c001",
  "category": "normal",
  "question": "买的东西不想要了，多久内能退？",
  "gold_doc_names": ["refund_policy_v2.md"],
  "gold_snippets": ["15 天内可申请无理由退款"],
  "answer_points": ["签收后 15 天内"],
  "should_reject": false
}
```

- `gold_snippets` 是**最小证据片段**，每条 1~2 个；
- `build_dataset.py` 会校验片段真实存在于 `gold_doc_names` 文档中；
- `should_reject` 用例不设 gold 片段。

## 生成与校验

```bash
cd d:/Code/VibeCoding/LangChainRAG
python benchmark/v2/eval/build_dataset.py
```

## 指标

| 指标 | 含义 |
|---|---|
| Recall@5 | top5 覆盖的 gold 片段比例 |
| Recall@20 | top20 覆盖的 gold 片段比例（候选召回上限） |
| HitRate@5 | top5 至少命中一条 gold 的题目比例 |
| AllHit@5 | top5 覆盖全部 gold 的题目比例 |
| MRR / NDCG@5 | 排序质量 |
| 正确拒答率 / 过度拒答率 | 拒答策略 |
| 忠实度 / 幻觉率 | 生成依据 |
| P50/P95 / Tokens | 延迟与成本 |

## 如何看结果

- **Recall@5 低、Recall@20 高** → 候选池里有 gold，瓶颈在排序，重排序有发挥空间。
- **Recall@5 和 Recall@20 都低** → 召回问题，先做混合检索、实体归一化、查询改写。
- **Recall@5 高、NDCG 低** → gold 找到了但排得靠后，重排序/排序策略有空间。
- **正确拒答率高、过度拒答率也高** → 阈值太严，误伤正常问题。

## 注意

- 不要为了压低 Recall 删除 gold 文档或改指标口径；
- 不要用“10 条 gold”人为压低，gold 保持最小必要证据；
- 每次改动用同一份 100 条评测集和同一知识库快照；
- 调阈值用 dev 集，最终数字用 held-out test 集（后续可拆分）。
