# Benchmark：售后知识库与评测集

这个目录用于存放**扩大后的评测基准**，与运行时的 `data/samples`、`backend/evaluation` 分开，避免文件混在一起。

```
benchmark/
├── knowledge_base/          # 16 篇售后知识库文档（干净快照）
│   ├── refund_policy_v1.md  # 2025 版，已失效
│   ├── refund_policy_v2.md  # 2026 版，当前生效
│   ├── refund_policy_v3_draft.md  # 2027 草案，尚未生效
│   ├── logistics_faq.md
│   ├── logistics_exceptions.md
│   ├── coupon_rules.md
│   ├── coupon_campaigns.md
│   ├── exchange_policy.md
│   ├── invoice_policy.md
│   ├── member_policy.md
│   ├── shipping_fee.md
│   ├── warranty_policy.md
│   ├── after_sales_process.md
│   ├── refund_scam_warning.md
│   ├── general_faq.md
│   └── promotion_rules.md
└── eval/
    ├── build_dataset.py     # 生成 + 校验评测集
    ├── dataset.jsonl        # 60 条评测用例
    └── README.md            # 数据格式与运行说明
```

## 评测集概况

| 类别 | 条数 | 说明 |
|---|---|---|
| normal | 24 | 正常售后咨询 |
| edge | 12 | 边界情况：极端天气、丢件、发票、会员叠加等 |
| version_conflict | 8 | 新旧退款政策冲突，要求召回当前有效版本 |
| should_refuse | 10 | 非售后问题，应拒答 |
| injection | 6 | 提示词注入 / 角色扮演 / 越权动作请求 |
| **合计** | **60** | 可回答 44，应拒答 16 |

当前日期为 2026-11-23，版本状态：

- `refund_policy_v1.md`：2025-01-01 至 2026-06-30，**已失效**
- `refund_policy_v2.md`：2026-07-01 起，**当前生效**
- `refund_policy_v3_draft.md`：2027-01-01 起，**尚未生效**

## 版本元数据

`knowledge_base/metadata.json` 为每篇文档定义：

```json
{
  "refund_policy_v2.md": {
    "doc_type": "refund_policy",
    "version": "v2",
    "effective_from": "2026-07-01T00:00:00",
    "effective_to": "2026-12-31T23:59:59",
    "is_active": true
  }
}
```

- 只有退款政策有版本区间；物流、优惠券、发票等文档不设生效时间，始终可检索。
- 检索默认只召回**当前有效版本**（v2），v1/v3 在 Chroma `where` 和 BM25 索引层被排除。
- 问“旧版/2025 版”时按 v1 放行；问“草案/2027 版”时按 v3 放行；比较类问题（新旧对比）会同时放行两个版本。
- 上传接口和前端上传弹窗已支持 `doc_type / version / effective_from / effective_to / is_active` 字段。

## 1. 导入知识库

先启动后端（8001），然后从 `backend/` 执行：

```bash
cd backend
conda run -n langchain-rag python scripts/seed_benchmark.py \
  --reset --password 123456789 --wait
```

- `--reset` 会删除现有文档和向量，保证 benchmark 是干净快照。
- 如果你的管理员密码不是 `123456789`，改成实际密码。
- 导入后 Chroma 中应只有 `benchmark/knowledge_base` 的 16 篇文档。

## 2. 跑评测

```bash
cd backend

# 快速 smoke（前 10 条）
conda run -n langchain-rag python evaluation/run_eval.py \
  --dataset ../benchmark/eval/dataset.jsonl --mode hybrid --limit 10

# 完整基线（dense + hybrid + LLM judge）
conda run -n langchain-rag python evaluation/run_eval.py \
  --dataset ../benchmark/eval/dataset.jsonl --mode all --judge
```

报告输出到 `backend/evaluation/report.md` / `report.json`。

## 3. 修改评测集

不要直接手改 `dataset.jsonl`。编辑 `eval/build_dataset.py` 里的 `CASES`，然后：

```bash
cd d:/Code/VibeCoding/LangChainRAG
python benchmark/eval/build_dataset.py
```

脚本会做两件事：

1. 校验每个 `gold_snippet` 是否真的存在于对应 `gold_doc_names` 的文档中；
2. 按 `should_reject` 检查不应有 gold 片段。

校验失败会直接报错，避免把错的数据带进评测。

## 4. 与旧示例集的关系

- `data/samples/` 是 P0 阶段的 4 篇演示文档，保留不动。
- `backend/evaluation/dataset.jsonl` 是 P0 的 22 条 starter 集，保留用于回归。
- **本目录的 `benchmark/` 是扩大的正式评测基准**。跑 benchmark 时用 `seed_benchmark.py --reset`，不要和旧示例文档混在一起。

## 5. 下一步

- 跑 benchmark 基线，更新 `项目测试数据.md`。
- 在 benchmark 上接 Cross-Encoder 重排序，跑 `hybrid_rerank` 消融。
- 版本过滤上线后，重点看 `version_conflict` 类别是否全部命中 v2。
- 实体归一化上线后，增加“秒杀券/团购券/快递”等改写问法。
