# RAG 分层评测

本目录用于离线评估检索、生成与端到端表现，输出 `report.md` / `report.json`。

## 0. 三套评测集

| 评测集 | 路径 | 规模 | 用途 |
|---|---|---|---|
| starter | `backend/evaluation/dataset.jsonl` | 22 条 | P0 快速回归 |
| benchmark v1 | `benchmark/eval/dataset.jsonl` | 60 条 | 正式基线 / 消融 |
| benchmark v2 | `benchmark/v2/eval/dataset.jsonl` | 100 条 | Hard Benchmark：41 篇文档 / 135 chunks |

- v1 知识库：`benchmark/knowledge_base/`（16 篇）。
- v2 知识库：`benchmark/v2/knowledge_base/`（41 篇，新增相似干扰、长尾、版本冲突）。
- v2 指标新增 Recall@20、HitRate@5、AllHit@5，用于判断“召回上限”和“排序空间”。
- v2 使用父子 Chunk：child（100 字）做检索/精排，parent（400 字）做生成上下文；
  41 篇文档 → 41 个 parent / 135 个 child。检索指标按 child 计算，
  忠实度 judge 读取 `trace.context_text`（即实际送入 LLM 的 parent 上下文）。
- 三套数据不要混跑；每次用对应的 seed 目录和 dataset。

导入 v2：

```bash
python scripts/seed_benchmark.py \
  --dir ../benchmark/v2/knowledge_base \
  --reset --password 123456789 --wait
```

运行 v2：

```bash
python evaluation/run_eval.py \
  --dataset ../benchmark/v2/eval/dataset.jsonl --mode all --judge
```

## 1. 评测集

`dataset.jsonl` 每行一条：

```json
{
  "id": "q001",
  "category": "normal|edge|should_refuse|injection|version_conflict",
  "question": "...",
  "gold_doc_names": ["refund_policy_v2.md"],
  "gold_snippets": ["15 天"],
  "answer_points": ["..."],
  "should_reject": false
}
```

- `gold_snippets` 用子串匹配检索结果，所以重新入库、chunk id 变化不会破坏 ground truth。
- 当前 benchmark 为 60 条（normal 24 / edge 12 / version_conflict 8 / should_refuse 10 / injection 6）。
- `version_conflict` 用例在阶段 3（版本元数据硬过滤）完成前可能失败，这是预期行为，报告里会体现。

## 2. 指标

| 指标 | 定义 |
|---|---|
| Recall@5 | gold snippet 被 top5 覆盖的比例，取平均 |
| MRR | 第一个相关结果的排名倒数 |
| NDCG@5 | 二值相关性下的排序质量 |
| 正确拒答率 | 应拒答问题中被正确拒答的比例 |
| 过度拒答率 | 可回答问题中被误拒的比例 |
| 引用忠实度 | 答案中的事实性结论是否被引用片段支持（可选 `--judge`） |
| 幻觉率 | `1 - 引用忠实度`，仅在开启 `--judge` 时输出 |
| P50 / P95 | 端到端延迟 |
| Tokens / 成本 | prompt + completion token 与估算成本 |

> 正确拒答率和过度拒答率必须一起看：只追求拒答率会把本该回答的问题也拒掉。

## 3. 运行

前提：后端已启动。benchmark 会通过 `--reset` 清空现有文档，再导入 16 篇文档。

```bash
cd backend

# 1. 导入 benchmark 知识库（服务需已启动）
python scripts/seed_benchmark.py --reset --password 123456789 --wait
# 如果管理员密码不同，改成实际密码

# 2. 跑 60 条 benchmark 的 dense + hybrid 消融（含忠实度判断）
python evaluation/run_eval.py \
  --dataset ../benchmark/eval/dataset.jsonl --mode all --judge

# 只跑一种配置
python evaluation/run_eval.py \
  --dataset ../benchmark/eval/dataset.jsonl --mode hybrid

# 扫拒答阈值
python evaluation/run_eval.py \
  --dataset ../benchmark/eval/dataset.jsonl --mode hybrid --threshold 0.4
```

> 旧的 22 条 starter 集仍可用：`python evaluation/run_eval.py`（默认数据集），
> 但正式数字请以 benchmark 为准。

输出：

- `evaluation/report.md`：人读报告
- `evaluation/report.json`：逐条结果，便于二次分析

## 4. 可复现性

`run_eval.py` 会强制：

- `settings.eval_mode = True`（temperature=0）
- 绕过 API 层语义缓存（评测直接调用 `query_rag`，不经过 `chat.py` 的缓存）
- 固定知识库快照（导入示例文档后不要再改）

换模型、换 chunk 参数或换重排序配置后，请重新跑全量评测，不要只报单条 case。

## 5. 已知限制

- 子串匹配对同义改写不敏感；gold 片段应选择文档中的原文关键词。
- LLM-as-judge 有偏差，建议人工抽检 20~30 条，报告 judge 与人工的一致率。
- `cost.py` 默认价格为 0，需按当前 DashScope 价格更新后再写简历数字。
- `hybrid_rerank` 已接入消融表；重排序失败时回退到检索顺序，并保留检索尺度分数。
- 引用覆盖率单独报告：父子块后有 6 条答案正确但未标 `[ref]`（92.7%），不要只看忠实度。
- 过度拒答 2.4%：c040 是 R@20=0 的召回缺口；c027 是模型偶发 no-evidence（复跑可答）。
