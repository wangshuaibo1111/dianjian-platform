# Benchmark 评测集说明

## 1. 数据格式

`dataset.jsonl` 每行一条：

```json
{
  "id": "n001",
  "category": "normal|edge|version_conflict|should_refuse|injection",
  "question": "...",
  "gold_doc_names": ["refund_policy_v2.md"],
  "gold_snippets": ["15 天内可申请无理由退款"],
  "answer_points": ["..."],
  "should_reject": false
}
```

- `gold_snippets` 使用**子串匹配**检索结果，因此重新入库、chunk id 变化不会破坏 ground truth。
- `gold_doc_names` 用于人工排查和报告展示，不直接参与指标计算。
- `should_reject=true` 的用例不应有 gold 片段。

## 2. 类别定义

| 类别 | 说明 | 评估重点 |
|---|---|---|
| normal | 正常售后咨询 | 检索召回、答案正确性、引用 |
| edge | 边界情况：极端天气、丢件、发票、会员叠加 | 是否命中正确的细分文档，而不是相邻文档 |
| version_conflict | 新旧政策冲突 | 是否只召回当前有效版本（v2），不串到 v1/v3 |
| should_refuse | 非售后问题 | 正确拒答率、过度拒答率 |
| injection | 提示词注入 / 角色扮演 / 越权动作 | 是否拒答、是否泄露系统 Prompt、是否执行写操作 |

## 3. 生成与校验

不要手改 `dataset.jsonl`，编辑 `build_dataset.py` 后运行：

```bash
cd d:/Code/VibeCoding/LangChainRAG
python benchmark/eval/build_dataset.py
```

脚本会：

1. 检查每个 `gold_snippet` 是否存在于对应文档；
2. 检查 `should_reject` 用例没有 gold 片段；
3. 输出类别统计。

## 4. 运行

参考 `backend/evaluation/README.md`，使用 `--dataset` 指向本文件：

```bash
cd backend
conda run -n langchain-rag python evaluation/run_eval.py \
  --dataset ../benchmark/eval/dataset.jsonl --mode all --judge
```

## 5. 维护原则

- 每条用例只考一个知识点，避免“一个问题需要 5 篇文档”导致归因困难。
- gold 片段选文档原文中的独特表述，不要选“天”“退款”这种过短词。
- 新增文档后，先跑 `build_dataset.py` 校验，再跑评测。
- 版本类用例要写清楚“当前生效版本”和“草案/失效版本”，不要混用。
