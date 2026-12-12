# Hard Benchmark v2

在 v1（16 篇文档 / 60 条评测）基础上扩容，用来解决 **Recall@5 饱和在 100%** 的问题。

## 结构

```
benchmark/v2/
├── build_kb.py              # 生成 v2 知识库（复制 v1 + 新增 25 篇）
├── knowledge_base/          # 41 篇文档
│   ├── metadata.json        # 版本/生效时间/启用状态
│   └── *.md
└── eval/
    ├── build_dataset.py     # v1 60 条 + 新增 40 条，自动校验 gold
    ├── dataset.jsonl        # 100 条评测用例
    └── README.md
```

## 知识库

- **41 篇文档**：v1 的 16 篇 + 新增 25 篇。
- 新增文档包括：
  - 相似干扰：跨境退款、退款诈骗、冷链物流、跨境物流、双 12 券、新人券、企业会员、企业发票、偏远地区运费、家电换装/保修、数码保修、美妆退货。
  - 长尾事实：商品目录（数码/美妆/玩具）、补偿政策、积分规则、退货运费。
  - 版本干扰：2024 已失效版、2028 草案版。
- `metadata.json` 定义 `doc_type / version / effective_from / effective_to / is_active`。
- 退款政策版本：v0 2024（失效）、v1 2025（失效）、v2 2026（当前）、v3 2027 草案（未生效）、v4 2028 草案（未生效）。

## 评测集

| 类别 | 条数 |
|---|---|
| normal | 42 |
| edge | 30 |
| version_conflict | 12 |
| should_refuse | 10 |
| injection | 6 |
| **合计** | **100**（可回答 84，应拒答 16） |

新增 40 条覆盖：

- 口语化/同义改写
- 实体/数字/商品参数
- 多跳/跨文档
- 否定/例外
- 跨境/冷链/新政策
- 2024/2028 版本冲突

每条 gold 保持 1~2 条最小证据片段，不使用“10 条 gold”人为压低 Recall。

## 检索配置

- **父子 Chunk**：`parent_chunk_size = 400`、`parent_chunk_overlap = 40`；
  `chunk_size = 100`、`chunk_overlap = 20`。
- 41 篇文档（每篇 134~308 字）→ **41 个父块 / 135 个子块**。
  子块切分与改造前的扁平 chunk **逐字一致**，因此检索指标可直接对比，
  变化只来自生成上下文（child 命中 → 完整 parent）。
- `retrieval_top_k = 20`（稠密/BM25 候选池）
- `final_top_k = 5`（精排后保留 5 个 child）
- `parent_context_top_k = 5`（按命中顺序去重后最多 5 个 parent 入 Prompt）
- 评测指标：Recall@5、Recall@20、HitRate@5、AllHit@5、MRR、NDCG@5

> 改完切块参数后必须重启后端再导入；切块发生在导入阶段。

## 基线结果（2026-11-24）

| 配置 | Recall@5 | Recall@20 | HitRate@5 | AllHit@5 | MRR | NDCG@5 | 正确拒答率 | 过度拒答率 | 忠实度 | P95 |
|---|---|---|---|---|---|---|---|---|---|---|
| dense | 89.3% | 100.0% | 90.5% | 88.1% | 0.682 | 0.729 | 100.0% | 0.0% | 88.0% | 4018 ms |
| hybrid | 88.7% | 98.8% | 90.5% | 86.9% | 0.697 | 0.748 | 87.5% | 0.0% | 91.4% | 4612 ms |

分类别看：

| 类别 | dense R@5 | hybrid R@5 | dense R@20 | hybrid R@20 |
|---|---|---|---|---|
| normal | 100.0% | 100.0% | 100.0% | 100.0% |
| edge | 91.7% | 95.0% | 100.0% | 100.0% |
| version_conflict | 45.8% | 33.3% | 100.0% | 91.7% |

结论：

- 总 Recall@5 已从 100% 降到 ~89%，不再是饱和基线。
- Recall@20 接近 100%，说明候选召回充足，**瓶颈在排序**，适合接 Cross-Encoder。
- 难度集中在 `version_conflict`：R@5 只有 33%~46%，R@20 仍有 92%~100%。
- hybrid 有 2 条软拒答（r005/r006），需要 no-evidence 后处理，不是 guard 问题。
- 忠实度下降主要是 100 字 chunk 导致 top5 上下文太短，后续用父子 Chunk 修复。

## P1 重排序结果（pilot + 完整评测）

对 hybrid top20 做 Cross-Encoder 精排，取 top5。

### 模型对比（retrieval-only，84 条可回答题）

| 配置 | Recall@5 | MRR | NDCG@5 | version R@5 | 平均 rerank 耗时 |
|---|---|---|---|---|---|
| hybrid 基线 | 88.7% | 0.697 | 0.748 | 33.3% | — |
| + gte-rerank-v2 | 95.2% | 0.839 | 0.858 | 79.2% | 210 ms |
| + qwen3.7-text-rerank | **97.6%** | **0.900** | **0.910** | **87.5%** | 236 ms |

### 完整生成评测（100 条，含 judge）

| 配置 | R@5 | R@20 | MRR | NDCG@5 | 正确拒答率 | 过度拒答率 | 忠实度 | P50 | P95 | Tokens |
|---|---|---|---|---|---|---|---|---|---|---|
| hybrid | 88.7% | 98.8% | 0.697 | 0.748 | 87.5% | 0.0% | 93.8% | 1291 ms | 4537 ms | 59228 |
| **hybrid_rerank** | **97.6%** | 98.8% | **0.900** | **0.910** | **100.0%** | 1.2% | 92.6% | 1588 ms | 4081 ms | 61908 |

结论：

- 整体 R@5 +8.9pp，version R@5 +54.2pp；
- normal 保持 100%，edge 95% → 98.3%；
- 正确拒答 87.5% → 100%；过度拒答 1.2% 仅 c040（R@20=0，召回缺口）；
- 忠实度 93.8% → 92.6%，基本持平；
- P50 +297ms（rerank 约 236ms），Tokens +4.5%，rerank fallback 0；
- 默认模型 `qwen3.7-text-rerank`，`gte-rerank-v2` 备选。

## P2 父子块结果（2026-11-26）

子块切分与改造前逐字一致（41/41 篇），所以检索指标完全不变；生成侧是父子块 + 引用约束 + no-evidence 的组合。

| 指标 | P1 child 直接入 Prompt | P2 父子块 + 引用约束/no-evidence |
|---|---|---|
| Recall@5 | 97.6% | 97.6% |
| 忠实度 | 92.6% | **97.6%** |
| 幻觉率 | 7.4% | **2.4%** |
| 引用覆盖率 | 97.6% | 92.7% |
| 过度拒答率 | 1.2% | 2.4% |
| Tokens | 61908 | 81800 |
| P95 | 4081 ms | 4318 ms |

- 同口径 80 条：忠实度 93.75% → 97.5%；
- 父子块单独上线（未加引用约束/no-evidence）时同口径 76 条 93.4% → 98.7%；
- v003（2027 草案退款时效）和 c039（当前 vs 2024 差 10 天）修正；
- c040 仍拒答（R@20=0，召回缺口）；c035/v002 仍失败（多文档冲突/版本归属）；
- 完整报告：`backend/evaluation/report.md`。

## 导入知识库

先启动后端（会使用 `chunk_size=100` 切块），然后从 `backend/` 执行：

```bash
cd backend
conda run -n langchain-rag python scripts/seed_benchmark.py \
  --dir ../benchmark/v2/knowledge_base \
  --reset --password 123456789 --wait
```

## 跑评测

```bash
cd backend

# smoke
conda run -n langchain-rag python evaluation/run_eval.py \
  --dataset ../benchmark/v2/eval/dataset.jsonl --mode hybrid --limit 10

# 完整 dense + hybrid（含忠实度判断）
conda run -n langchain-rag python evaluation/run_eval.py \
  --dataset ../benchmark/v2/eval/dataset.jsonl --mode all --judge
```

报告输出：

- `backend/evaluation/report.md`
- `backend/evaluation/report.json`

建议在跑 v2 前先备份 v1 报告：

```bash
cp backend/evaluation/report.md backend/evaluation/report_v1.md
cp backend/evaluation/report.json backend/evaluation/report_v1.json
```

## 预期

- Recall@5 应从 100% 降到 **60%~85%**；
- Recall@20 应明显高于 Recall@5，说明候选池里有 gold，瓶颈在排序；
- 这样接 Cross-Encoder 重排序后，才能观察到 Recall@5 / NDCG@5 的变化；
- 如果 Recall@20 也低，说明瓶颈在召回，应先做混合检索/实体归一化/查询改写。

## 与 v1 的关系

- v1 保留在 `benchmark/knowledge_base` 和 `benchmark/eval`，不要混用。
- v2 是独立快照；跑 v2 时用 `--reset` 清空当前 Chroma，再导入 v2。
- v1 的历史报告保留在 `backend/evaluation/report_benchmark_before_guard.md` 等文件。
