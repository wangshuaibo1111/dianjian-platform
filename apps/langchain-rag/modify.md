# 项目二改造 + 三项目求职准备计划

> 本文档记录「简历项目.md 项目二」与本项目的差距、需要改造的内容、实施顺序与验收标准；并补充三项目组合对实习/校招/外企岗位的匹配度评估、简历与 GitHub 呈现清单、求职准备优先级。
>
> 创建日期：2026-11-23

---

## 0. 改造前存档

改造开始前的代码基线：

| 项目 | 值 |
|---|---|
| 提交 | `a5b0d78 feat: 混合检索升级 — RRF融合排序 + jieba中文分词 + BM25索引缓存` |
| 标签 | `backup-before-rag2-20261123`（本地 + 远程） |
| 备份分支 | `backup/before-rag2`（本地 + 远程） |

回退方式：

```bash
# 切到存档分支
git switch backup/before-rag2

# 回到开发主线
git switch master

# 已提交改动但想彻底回到存档点（会丢弃之后的提交，慎用）
git reset --hard backup-before-rag2-20261123
```

---

## 1. 能力对照

| 项目二要求 | 当前项目 | 结论 |
|---|---|---|
| BM25 + 向量双路召回 | `backend/app/rag/retriever.py` 已实现，jieba 分词 | ✅ 达标 |
| RRF 融合 | `retriever.py` 已实现，k=60 | ✅ 达标 |
| **Cross-Encoder 重排序** | 完全没有；README 写了“重排序”但代码里不存在 | ❌ 缺失 |
| **相似度阈值拒答** | 低于阈值时走通用 Prompt 自由发挥，且 Prompt 明确要求“不要提及知识库中没有” | ❌ **语义相反** |
| 引用溯源 | 有 `[ref:N]` + 文档名 + 预览 + 分数 | ⚠️ 基础版，缺文档 ID/段落/版本 |
| **版本元数据硬过滤** | Document 模型无版本字段，检索无 `where` 过滤 | ❌ 缺失 |
| **实体归一化** | 无 | ❌ 缺失 |
| **父子 Chunk** | 单一 500 字切分 | ❌ 缺失 |
| **分层评测体系** | 只有单元测试 + Locust 压测 | ❌ 缺失 |
| LangGraph 编排 | 纯 LCEL 单函数链路 | ⚠️ 可选（LangChain 已满足技术栈） |

**总体判断**：当前是“BM25 + 向量双路召回 → RRF 融合 → 引用展示”的 RAG 1.5 版本。拒答机制和评测体系是必须补的短板，否则简历中“阈值拒答”“Recall@5 提升”“幻觉率下降”等描述不成立。

### 1.1 故事 claim 与代码证据

面试故事里项目二只依赖下面 6 句话。改造的目标不是堆功能，而是让每一句都有代码和数字证据。

| 故事里的说法 | 当前仓库状态 | 要做什么 |
|---|---|---|
| 第一版就是普通 RAG | git 初始提交 | 保留历史，不要 squash |
| BM25 + 向量双路 + RRF | `retriever.py` 已有 | 修 RRF 用正文当 key 的 bug |
| Cross-Encoder 精排 | 没有 | 新建 `reranker.py`，接入链路 |
| 阈值拒答，不再自由发挥 | **反的**：低于阈值走通用 Prompt 自由回答 | 改 `chain.py` 拒答分支 |
| 版本元数据硬过滤 | 没有 | Document 加字段 + Chroma where + BM25 过滤 |
| 实体归一化 | 没有 | 新建 `normalization.py`，BM25 索引/查询共用 |
| 分层评测 + 三组消融 | 没有 | 新建 `backend/evaluation/` |
| 引用可溯源 | 基础版（文档名+预览+分数） | 增加 document_id / chunk_index / version |
| P95 + 单次成本 | 没有 | trace 埋点 + 评测统计 |

> 故事里**没有**提到 LangGraph、查询重写、父子 Chunk。前两个不要为了关键词硬加；父子 Chunk 是简历里有、故事里没有——二选一：实现它，或从简历删掉。

---

## 2. 改造清单

> 2.1~2.10 是需求与验收标准；代码级改动已写入各小节，实施顺序与最小路径见第 4 节。

### P0 — 必须完成

#### 2.1 拒答机制

**现状**

- `backend/app/rag/chain.py` 中，当 `best_score < settings.similarity_threshold` 时，切换到 `GENERAL_SYSTEM_PROMPT`，用模型自身知识回答。
- Prompt 规则明确写着“如果知识库中没有相关信息，直接用自己的知识回答，不要提及知识库中没有”。
- 这正是项目二要解决的幻觉来源。

**目标**

- 相关度低于阈值 → 固定拒答话术（如“暂未找到相关信息，建议联系人工客服”），**不调用 LLM**。
- 增加明确的“越界/无依据”分支，不再静默降级成通用对话。
- 拒答状态贯通：API 返回 `is_rejected` → Message 落库 → 前端展示为独立样式。
- 阈值基于**重排序分数**判定（见 2.4），不再使用混合量纲的 `score`。
- 如需保留通用闲聊能力，拆成独立模式或显式开关，不与 RAG 问答混在一起。

**代码级改动**

- `chain.py` 增加统一返回对象：

  ```python
  @dataclass
  class RAGResult:
      answer: str
      citations: list[dict]
      rejected: bool
      reason: str          # "low_relevance" | "empty_kb" | "ok"
      trace: dict
  ```

- `query_rag()` 改为返回 `RAGResult`；拒答分支不调用 LLM：

  ```python
  best = max((d["final_score"] for d in docs), default=0.0)
  if settings.strict_rag and best < settings.refusal_threshold:
      return RAGResult(
          answer=settings.refusal_message,
          citations=[],
          rejected=True,
          reason="empty_kb" if not docs else "low_relevance",
          trace=...,
      )
  ```

- 删除 RAG Prompt 中“知识库没有就用自己的知识回答”的规则；改成“只依据参考内容回答，不足以回答就明确说明”。
- 通用闲聊 / 多模态图片问答走独立 `general` 模式（前端开关或 `ChatRequest.mode`），不静默降级。

**涉及文件**

- `backend/app/rag/chain.py`
- `backend/app/config.py`
- `backend/app/api/chat.py`
- `backend/app/models/message.py`
- `backend/app/schemas/chat.py`
- `frontend/src/components/Chat/MessageBubble.tsx`

**验收标准**

- [x] 知识库无关问题返回固定拒答话术，且不产生 LLM 调用。
- [x] 拒答消息在数据库中可区分（`is_rejected` 或等价字段）。
- [x] 前端对拒答消息有独立展示。
- [ ] 阈值可通过配置调整，并在评测集上标定。

**补充：安全意图拦截（已实现）**

- 新增 `backend/app/rag/guard.py`：规则优先，覆盖 action / roleplay / instruction_override / prompt_extraction / bypass；可选 LLM 兜底（`guard_llm_enabled`，默认关闭）。
- 命中后返回固定话术，`unsafe=True`，不进入检索和 LLM。
- `query_rag` 在检索前执行，Trace 记录 `decision=guard_blocked`。

#### 2.2 引用溯源增强

**现状**

- citation 只有 `document_name`、`content_preview`、`score`。
- 缺少 `document_id`、`chunk_index`、版本信息、父块定位。
- 生成后直接用正则删除 `[ref:N]` 标记，前端无法行内跳转。

**目标**

- citation 增加 `document_id`、`chunk_index`、`version`、`parent_chunk_id`（为父子块预留）。
- Prompt 强制“只依据给定片段回答，每个结论必须带 `[ref:N]`”。
- 保留行内引用标记，前端渲染为可点击的上标/角标，点击定位到引用卡片。

**代码级改动**

- citation 字段统一为：`document_id`、`chunk_id`、`chunk_index`、`document_name`、`version`、`parent_chunk_id`、`content_preview`、`score`。
- SSE 增加 `rejected` 事件（`{"type": "rejected", "reason": "..."}`）；`MessageOut` 增加 `is_rejected`、`latency_ms`、`token_usage`。
- 前端对 `rejected` 消息显示独立样式（如“未找到知识库依据”），引用卡片展示版本与 chunk 定位。

**涉及文件**

- `backend/app/rag/chain.py`
- `backend/app/schemas/chat.py`
- `frontend/src/components/Chat/MessageBubble.tsx`
- `frontend/src/components/Chat/CitationCard.tsx`

**验收标准**

- [x] citation 字段完整，包含文档 ID 与 chunk 定位。
- [ ] 回答中的引用可跳转到对应引用卡片。
- [x] 不存在的 `[ref:N]` 被忽略，不产生悬空引用。

#### 2.3 分层评测体系

**现状**

- 只有单元测试和 Locust 压测，没有任何检索/生成质量指标。
- 无法产出简历所需的召回率、幻觉率、拒答率、P95 延迟、单次成本。

**目标**

新建 `backend/evaluation/`：

- **评测集**：50~100 条 JSONL，字段包含 `question`、`gold_doc_names`、`gold_snippets`、`answer_points`、`category`、`should_reject`。
  - 覆盖：正常咨询、边界问题、应拒答问题、提示词注入、版本冲突。
- **检索层**：Recall@5、MRR、NDCG@5。
- **生成层**：引用忠实度、幻觉率、正确拒答率（LLM-as-judge + 规则校验）。
- **端到端**：P50/P95 延迟、单次查询 token 成本。
- **消融对比**：同一评测集跑三种配置：
  1. 纯向量检索
  2. 混合检索 + RRF
  3. 混合检索 + RRF + Cross-Encoder 重排序
- 评测时绕过语义缓存，temperature 设为 0，保证可复现。

**代码级改动**

- 目录：`backend/evaluation/` 下放 `README.md`、`dataset.jsonl`、`run_eval.py`、`metrics.py`、`judge.py`、`cost.py`、`report.md`（运行产物）。
- 数据集字段：`id`、`question`、`category`（normal / edge / should_refuse / injection / version_conflict）、`gold_doc_names`、`gold_snippets`、`answer_points`、`should_reject`。
- 不建议用 `doc_{id}_chunk_{i}` 作为 gold（重新入库会变）；用文档名 + 文本片段匹配，或给 chunk 加内容哈希作为稳定 ID。
- 指标口径：
  - **Recall@5**：gold 片段是否出现在 top5，覆盖率取平均。
  - **MRR**：第一个相关结果排名倒数。
  - **NDCG@5**：二值相关性下的排序质量。
  - **正确拒答率**：应拒答问题中被正确拒答的比例。
  - **过度拒答率**：可回答问题中被误拒的比例（必须一起报，否则只追求拒答率会伤害体验）。
  - **引用忠实度**：答案中每个 claim 是否有引用片段支持（LLM judge + 20~30 条人工抽检）。
  - **幻觉率**：明确一种定义（无依据 claim 占比，或应拒答但未拒答比例），不要含糊。
- 消融：`run_eval.py --mode dense|hybrid|hybrid_rerank`；固定知识库快照、`temperature=0`、绕过语义缓存。
- 阈值标定：扫 `refusal_threshold`（如 0.2~0.6），报告正确拒答率 vs 过度拒答率的曲线，选业务可接受点并写进 README。

> 2026-11-23 更新：已建立 `benchmark/` 独立目录（16 篇文档、60 条评测集），生成脚本 `benchmark/eval/build_dataset.py`，导入脚本 `backend/scripts/seed_benchmark.py`。正式基线以 benchmark 为准；旧的 22 条 starter 集保留做回归。
>
> 2026-11-24 更新：建立 **Hard Benchmark v2**（`benchmark/v2/`）：41 篇文档、135 个 chunk、100 条评测集；`chunk_size=100`、`retrieval_top_k=20`、`final_top_k=5`；新增 Recall@20、HitRate@5、AllHit@5。用于解决 v1 的 Recall@5 饱和问题。

**涉及文件（新建）**

- `backend/evaluation/README.md`
- `backend/evaluation/dataset.jsonl`
- `backend/evaluation/run_eval.py`
- `backend/evaluation/metrics.py`
- `backend/evaluation/judge.py`
- `backend/evaluation/cost.py`
- `backend/evaluation/report.md`（运行产物）

**验收标准**

- [x] 评测脚本可一键运行并输出 Markdown/JSON 报告。
- [x] 报告包含三种配置的对比表（dense / hybrid / hybrid_rerank）。
- [x] 指标包含 Recall@5、MRR、NDCG@5、引用忠实度、幻觉率、正确拒答率、P95 延迟、单次成本。
- [x] 评测结果可复现（固定知识库、固定随机性、绕过缓存）。

### P1 — 高价值

#### 2.4 Cross-Encoder 重排序

**改造链路**

```
稠密 Top10 + BM25 Top10
  → RRF 融合
  → 取 Top20
  → Cross-Encoder 精排
  → 阈值拒答判定
  → final_top_k(5) 送入生成
```

**要点**

- 新增 `backend/app/rag/reranker.py`。
- 把一直未使用的 `settings.final_top_k` 真正接入链路。
- 重排序模型优先考虑 DashScope 的 TextReRank 接口（与现有 API Key、云调用体系一致，不引入 torch）。pilot 对比后默认 `qwen3.7-text-rerank`，`gte-rerank-v2` 作为备选；本地 `BAAI/bge-reranker-base` 为离线备选。
- 重排序不可用时回退到检索顺序，并保留检索尺度分数，避免量纲不一致导致全量误拒答。
- 拒答阈值改用重排序分数（统一 0~1 量纲）。

**代码级改动**

- `reranker.py` 暴露 `rerank(query, candidates, top_n=settings.final_top_k)`；DashScope TextReRank 适配器（默认 qwen3.7-text-rerank，gte-rerank-v2 备选）+ 异常/超时回退 RRF。
- `retrieve_documents(..., mode="dense|hybrid|hybrid_rerank")`；RRF 后取 `rerank_top_n`（20），重排序后取 `final_top_k`（5）。
- 候选统一用 `chunk_id` 作为 key；返回 `dense_score`、`bm25_rank`、`rrf_score`、`rerank_score`、`final_score`。
- 环境确认：在项目 conda 环境执行 `python -c "from dashscope import TextReRank; print('ok')"`；当前默认 Python 未安装 `dashscope`，需先 `conda activate langchain-rag`。

**涉及文件**

- `backend/app/rag/reranker.py`（新建）
- `backend/app/rag/retriever.py`
- `backend/app/rag/chain.py`
- `backend/app/config.py`
- `backend/requirements.txt`（如采用本地模型）

**验收标准**

- [x] 重排序节点可独立开关（`RERANK_ENABLED`）。
- [x] 重排序失败时自动回退，不影响问答可用性（回退保留检索尺度分数）。
- [x] 评测集上 Recall@5 88.7% → 97.6%，NDCG@5 0.748 → 0.910，version R@5 33.3% → 87.5%。
- [x] 阈值 0.5 在 Hard v2 上完成回归：正确拒答 100%，过度拒答 1.2%（仅 c040 召回缺口）。

#### 2.5 版本元数据硬过滤

**目标**

- `Document` 模型增加 `version`、`effective_from`、`effective_to`、`is_active`（或 `superseded_by`）。
- 版本信息写入 chunk metadata。
- 上传接口与前端上传弹窗支持填写版本/生效时间。
- 查询时 Chroma 使用 `where` 过滤（建议时间存 epoch 时间戳）。
- BM25 检索同样按版本过滤，文档状态变化时失效索引。
- 支持“同名文档新版本自动顶替旧版本”，或管理员手动下线。

**代码级改动**

- `Document` 字段：`version`、`doc_type`、`effective_from`、`effective_to`、`is_active`。
- chunk metadata 写入：`is_active_int`、`effective_from_ts`、`effective_to_ts`；open-ended 的 `effective_to_ts` 用 `4102444800`（2100-01-01），避免 Chroma 处理 null。
- Chroma 过滤示例：

  ```python
  where = {"$and": [
      {"is_active_int": {"$eq": 1}},
      {"effective_from_ts": {"$lte": now_ts}},
      {"effective_to_ts": {"$gte": now_ts}},
  ]}
  ```

- BM25 只从有效 chunk 建索引；文档增删/版本变更时 `invalidate_bm25_cache()`；时间窗口边界加短 TTL 或签名校验。
- 语义缓存抽到 `backend/app/rag/semantic_cache.py`，提供 `clear_semantic_cache()`；文档上传/删除/版本变更时调用。
- SQLite 迁移：`database.py` 用 `PRAGMA table_info` 检查缺列，再 `ALTER TABLE` 添加；不要要求用户删库重建。

**涉及文件**

- `backend/app/models/document.py`
- `backend/app/schemas/document.py`
- `backend/app/services/document_service.py`
- `backend/app/rag/vector_store.py`
- `backend/app/rag/retriever.py`
- `backend/app/api/documents.py`
- `frontend/src/components/KnowledgeBase/UploadModal.tsx`
- `frontend/src/components/KnowledgeBase/DocumentTable.tsx`

**验收标准**

- [x] 新旧版本政策同时入库时，问答只召回当前有效版本。
- [x] 旧版本失效后，BM25 与向量检索均不再命中。
- [x] 提供一组 v1/v2 退款政策示例文档用于演示。
- [x] 评测集中加入“版本串答”用例并验证通过（v001 已从 7 天修正为 15 天）。

#### 2.6 实体归一化

**目标**

- 新建同义词归一化模块，例如：团购券/秒杀券 → 券，快递/配送/发货 → 物流，退货/退款/退钱 → 退款。
- 入库时生成 `normalized_content`，供 BM25 使用；查询时同样归一化。
- 同义词表配置化，便于扩展，并配单元测试。

**代码级改动**

- 新建 `normalization.py`，提供 `SYNONYMS` 字典和 `normalize_entities(text)`。
- 最简接法：BM25 的 `preprocess_func=lambda text: jieba.lcut(normalize_entities(text))`，索引和查询共用；原始 `content` 保留用于展示和引用。
- 过度归一化（如“券”太宽）用同义词扩展而非完全替换；在评测中验证，必要时保留原始 token。
- 单元测试覆盖主要映射、幂等性和不误伤（如“优惠券”不应变成无意义 token）。

**涉及文件**

- `backend/app/rag/normalization.py`（新建）
- `backend/app/utils/text_splitter.py` 或文档入库流程
- `backend/app/rag/retriever.py`
- `backend/tests/test_normalization.py`（新建）

**验收标准**

- [ ] 归一化前后 BM25 召回结果有可观察差异。
- [ ] 同义词表可通过配置扩展。
- [ ] 单元测试覆盖主要映射与幂等性。

### P2 — 结构升级（视时间投入）

#### 2.7 父子 Chunk

**实际实现（与初版方案的差异）**

没有新建 `ParentChunk` 表，而是把 `parent_text` 写入每个 child 的 Chroma metadata：
- benchmark v2 的 41 篇文档每篇 134~308 字，天然就是一个父块；
- child（100 字）用于向量/BM25/精排，命中后按 `parent_chunk_id` 去重，最多取 5 个父块入 Prompt；
- 不增加回表查询，父子块随向量命中一起返回；当前文档量级下 metadata 冗余可接受。
- 长文档仍按 Markdown 标题分节打包到 400 字父块；超长节再递归切分。

**代码级改动**

- `backend/app/utils/text_splitter.py`：`split_into_parents()` + `split_text_parent_child()`。
- `backend/app/services/document_service.py`：入库改用 `split_text_parent_child`。
- `backend/app/rag/chain.py`：`expand_to_parents()`、`doc_context_text()`；引用按去重后的 parent 列表编号。
- `backend/app/config.py`：`parent_chunk_size=400`、`parent_chunk_overlap=40`、`parent_context_top_k=5`。
- `backend/evaluation/run_eval.py`：judge 读取 `trace.context_text`，保证裁判看到的是实际喂给 LLM 的上下文。
- 现有知识库需重新入库（v2 benchmark 已重建）。

**验收标准**

- [x] 检索命中子块后，生成阶段使用完整父块。
- [x] 多个子块命中同一父块时只送一次。
- [x] 引用信息同时标识子块与父块（`chunk_id` + `parent_chunk_id`）。
- [x] 子块切分与改造前逐字一致（41/41 篇），检索指标可直接对比。

**评测结果（100 条，含 judge）**

| 指标 | P1 child 直接入 Prompt | P2 父子块 | 变化 |
|---|---|---|---|
| Recall@5 | 97.6% | 97.6% | 不变（子块逐字一致） |
| 忠实度 | 92.6% | **97.6%** | **+5.0pp** |
| 幻觉率 | 7.4% | **2.4%** | **-5.0pp** |
| 引用覆盖率 | 97.6% | 92.7% | -4.9pp |
| 过度拒答率 | 1.2% | 2.4% | +1.2pp |
| P95 | 4081 ms | 4318 ms | +237 ms |
| Tokens | 61908 | 81800 | **+32.1%** |

- 同口径 80 条：忠实度 93.75% → 97.5%（+3.75pp）。
- 口径说明：最终 97.6% 是父子块 + 引用约束 + no-evidence 的组合；父子块单独上线（未加引用约束）时同口径 76 条 93.4% → 98.7%，不要全部归因于父子块。
- v003/c039 修正；c040 仍拒答（召回缺口）；c035/v002 仍失败（多文档冲突/版本归属）。
- 配套修复：加强引用约束；新增引用覆盖率指标；no-evidence 后处理（软拒答 → `rejected=True, reason=no_evidence`）。

#### 2.8 LangGraph 编排（可选）

- 当前 LCEL 链路较薄，仅在计划继续做项目三（Agent）时建议迁移。
- 目标图：`route → normalize → retrieve → rerank → grade → generate/refuse → cite`。
- 若不做项目三，可暂缓。

#### 2.9 可观测性 + 反馈闭环

- 每次请求记录 JSONL trace：召回候选、RRF 分、重排序分、阈值决策、prompt/completion tokens、耗时。
- 补充用户点赞/点踩接口（`FeedbackRequest` 已定义但无路由），结果落库，作为评测集扩增来源。

**Trace 字段**

- `trace_id`、`timestamp`、`question`、`mode`、`retrieval`（候选与 dense/BM25/RRF 分）、`rerank`（rerank_score）、`decision`（answer/reject）、`answer`、`citations`、`latency_ms`（retrieval/rerank/generation/total）、`token_usage`、`model`。
- Token 从 `AIMessage.usage_metadata` 取；当前用了 `StrOutputParser` 会丢，改成 `prompt | llm` 后取 `.content` 和 `.usage_metadata`；多模态 DashScope 直接调用取 `response.usage`。
- 每次请求写一行 JSONL 到 `data/traces/`，评测脚本直接读取；生产环境注意脱敏，不要记录完整用户隐私。

**验收标准**

- [ ] 每次问答可追溯到完整决策链路。
- [ ] trace 可直接用于评测脚本统计。
- [ ] 反馈接口可用并落库。

#### 2.10 领域对齐到“电商售后”

- 系统 Prompt 从“商品知识库助手”改为“电商售后助手”。
- 准备售后示例文档：`refund_policy_v1.md`、`refund_policy_v2.md`、物流 FAQ、优惠券规则。
- 评测集按售后场景编写。
- 代码架构不变，主要是数据与 Prompt。

**代码级改动**

- `data/samples/` 放 `refund_policy_v1.md`、`refund_policy_v2.md`、`logistics_faq.md`、`coupon_rules.md`。
- `backend/scripts/seed_samples.py` 用管理员账号导入示例文档。
- 系统 Prompt 从“商品知识库助手”改为“电商售后助手”。
- 多模态图片问答保持独立模式，不混入严格 RAG 的拒答判定。

**验收标准**

- [ ] 示例知识库覆盖退款、物流、优惠券三类问题。
- [ ] 版本过滤和拒答可在该知识库上演示。
- [ ] 评测集与知识库版本一一对应。

#### 2.11 配置项汇总与迁移

**`config.py` 新增/启用**

```python
strict_rag: bool = True
refusal_threshold: float = 0.5       # 当前无重排序，用稠密/归一化 RRF 分数；P1 上线后重新标定
refusal_message: str = "暂未找到相关信息，建议联系人工客服。"
content_blocked_message: str = "图片内容不合规，请更换图片后重试。"
rerank_enabled: bool = True          # P1 已接入 Cross-Encoder
rerank_model: str = "qwen3.7-text-rerank"  # gte-rerank-v2 为备选
rerank_top_n: int = 20               # RRF 后进入重排序的候选数
final_top_k: int = 4                 # 重排序后送入生成的条数（已有但未使用）
trace_enabled: bool = True
trace_dir: Path = Path(__file__).parent.parent.parent / "data" / "traces"
eval_mode: bool = False              # 评测时绕过语义缓存、temperature=0
```

**SQLite 迁移**

- `documents`：`version`、`doc_type`、`effective_from`、`effective_to`、`is_active`
- `messages`：`is_rejected`、`latency_ms`、`token_usage`
- 在 `database.py` 用 `PRAGMA table_info` 检查，缺列则 `ALTER TABLE`；不要删库重建。

**Git 提交节奏**

让 commit 历史和故事一致，不要最后一次性 squash：

1. `refactor: RRF 使用 chunk_id 作为融合 key`
2. `feat: 阈值拒答与引用溯源`
3. `feat: Cross-Encoder 重排序`
4. `feat: 版本元数据硬过滤与实体归一化`
5. `feat: 分层评测与三组消融`
6. `feat: 父子 Chunk（如实现）`
7. `docs: README / 架构图 / 评测报告`

---

## 3. 顺手修复项

| 编号 | 问题 | 位置 | 处理方式 |
|---|---|---|---|
| F1 | RRF 用正文当 key，相同段落会合并并丢失元数据，版本治理场景下尤其危险 | `backend/app/rag/retriever.py` | 改用 `chunk_id` 作为融合 key |
| F2 | 文本模型硬编码 `qwen-plus`，`LLM_MODEL` 配置无效 | `backend/app/rag/chain.py` | 文本用 `settings.text_model`，多模态用 `settings.vision_model` |
| F3 | `final_top_k`、`semantic_cache_threshold` 是死配置 | `backend/app/config.py` | 接入链路或删除 |
| F4 | 语义缓存阈值硬编码 0.95 | `backend/app/api/chat.py` | 改用配置项 |
| F5 | README 声称有“查询重写”“重排序”，代码不存在 | `README.md` | 实现后保留描述，或在实现前修正文档 |
| F6 | 语义缓存不随文档变更失效，会返回旧政策答案 | `backend/app/api/chat.py` | 文档增删/版本变更时清空缓存 |
| F7 | SSE 并非逐 token 流式，一次性返回全文 | `backend/app/api/chat.py` | 后续可选优化 |
| F8 | `FeedbackRequest` 已定义但无路由 | `backend/app/schemas/chat.py` | 见 2.9 |
| F9 | Prompt 未对用户输入和检索内容做明确分隔，存在注入风险 | `backend/app/rag/chain.py` | 用分隔符包裹输入，评测集加入注入用例 |

> 环境确认（不属于代码修复）：默认 Bash 的 Python 不是项目环境；项目 conda 环境（`D:/develop/anaconda3/envs/langchain-rag/python.exe`）已确认 `dashscope.TextReRank` 可用，`sentence_transformers` / `ragas` / `langgraph` 未安装。P1 已实测：`qwen3.7-text-rerank` 优于 `gte-rerank-v2`，默认使用前者。

---

## 4. 实施顺序

| 阶段 | 内容 | 状态 |
|---|---|---|
| 0 | 环境确认 + 售后示例文档 + 配置/迁移 + F1~F4 修复 | ✅ 已完成 |
| 1 | 拒答 + 引用字段 + trace 埋点（RAGResult） | ✅ 已完成（行内角标跳转待补） |
| 1.5 | 安全意图拦截（action / injection guard） | ✅ 已完成（6/6 硬拒答，0ms / 0 token） |
| 2 | Cross-Encoder 重排序 + 阈值标定 | ✅ 已完成：R@5 88.7→97.6，version 33.3→87.5，MRR 0.697→0.900，NDCG 0.748→0.910；P50 +297ms |
| 3 | 版本硬过滤 + 实体归一化 + 语义缓存失效 | 🟡 版本硬过滤 ✅（v001 修正为 15 天）；实体归一化待做 |
| 4 | 分层评测 + 三组消融 + 指标报告 | ✅ Hard v2 三配置消融完成（dense/hybrid/hybrid_rerank） |
| 5 | 父子 Chunk（按需；不做则从简历删除） | ✅ 已完成（41 parent / 135 child；忠实度 92.6→97.6，Tokens +32%） |
| 6 | 呈现：README / 英文版 / Docker / demo / 仓库清理 | ⬜ 待开始 |

> **最小可行路径**：阶段 0 → 1 → 2 → 4。做完这四步，故事里的“重排序、拒答、评测、消融”就都能真实讲出来；阶段 3 是数据治理差异化，建议紧跟；阶段 5 视时间投入。
>
> **不要做的事**：
> - 不迁 LangGraph：故事没提，简历技术栈改成 LangChain 即可；项目三再用。
> - 不实现查询重写：README 里那条删掉。
> - 多模态图片问答走独立模式，不混入严格 RAG 的拒答判定。
> - 不先写简历数字：先跑评测，再填数字。
> - 不把父子 Chunk、MCP、Java 权威层写成已完成：没实现就不写。

---

## 5. 待确认事项

- [ ] **领域对齐**：是切换到“电商售后”场景（推荐，与简历一致），还是保留现有“商品知识库”？
- [x] **重排序模型**：DashScope `qwen3.7-text-rerank`（pilot 整体 R@5 97.6% / version 87.5%）优于 `gte-rerank-v2`（95.2% / 79.2%），默认使用前者；本地 `bge-reranker-base` 为离线备选。
- [ ] **严格拒答 vs 通用对话**：`strict_rag=True` 为默认；通用闲聊和多模态是否作为独立模式保留？
- [x] **父子 Chunk**：已实现（400 字 parent / 100 字 child，parent 上下文去重后入 Prompt）。
- [ ] **LangGraph**：故事未提；若不做项目三，简历技术栈改为 LangChain，不必迁移。
- [ ] **评测集来源**：全部自建，还是先从历史会话/用户反馈中抽样再补全？

---

## 6. 预期产出指标（简历用）

改造完成后，评测报告应至少包含以下数字：

| 指标 | 说明 | 目标 |
|---|---|---|
| Recall@5 | 检索召回率 | 对比纯向量有提升 |
| MRR | 首个相关结果排名 | 有基线值与提升值 |
| NDCG@5 | 排序质量 | 有基线值与提升值 |
| 引用忠实度 | 答案是否基于引用内容 | 越高越好 |
| 幻觉率 | 无依据回答比例 | 相比改造前下降 |
| 正确拒答率 | 应拒答问题被正确拒答的比例 | 越高越好 |
| 过度拒答率 | 可回答问题被误拒的比例 | 越低越好，与正确拒答率一起看 |
| P95 延迟 | 端到端响应延迟 | 记录基线 |
| 单次查询成本 | prompt + completion tokens | 记录基线 |

**指标口径**

完整定义见 2.3 与 `backend/evaluation/README.md`。对外展示时至少同时报“正确拒答率”和“过度拒答率”，避免只挑好看的数字；幻觉率必须写明是“无依据 claim 占比”还是“应拒答但未拒答比例”。

建议在 `backend/evaluation/report.md` 中固定一张消融对比表：

| 配置 | Recall@5 | MRR | NDCG@5 | 幻觉率 | 正确拒答率 | 过度拒答率 | P95 | 单次成本 |
|---|---|---|---|---|---|---|---|---|
| 纯向量 | | | | | | | | |
| 混合 + RRF | | | | | | | | |
| 混合 + RRF + 重排序 | | | | | | | | |

---

## 7. 不改动项

- 不迁移 Qdrant / Milvus：Chroma 对当前数据量足够。
- 不替换 DashScope 嵌入为本地 Sentence-Transformers：会显著增加依赖与环境负担。
- 保留现有额外能力：多模态、JWT/权限、前端、语义缓存、限流、Locust 压测，这些是超出项目二的加分项。
- 不为凑技术栈全面重写现有链路。

---

## 8. 三项目组合评估（投递视角）

> 本节评估「项目一（同城探店）+ 项目二（RAG 知识助手）+ 项目三（售后执行 Agent）」作为整体，对实习、校招、外企岗位的匹配度。项目一/三不在本仓库，按简历描述评估。

### 8.1 组合结论

- **业务叙事完整**：交易 → 售后知识 → 售后执行，形成电商全链路故事，面试很好讲。
- **技术广度足够**：Java 后端 + Redis/MySQL 高并发 + Python AI + Agent + 前端全栈。
- **差异化在项目三**：LLM 只生成操作提案，高风险操作人工确认，最终校验与落库由 Java 权威层完成——这是大多数学生项目没有的。
- **但项目不能替代**：学校、实习、算法题、CS 基础、系统设计、英语。头部大厂和外企的最终录用仍取决于这些。

| 维度 | 评分 | 说明 |
|---|---|---|
| 业务叙事 | ★★★★★ | 交易→知识→执行，闭环清晰 |
| 技术广度 | ★★★★★ | Java + Python + AI + 前端 |
| 技术深度 | ★★★☆☆ | 取决于项目二/三是否真正落地、有无数据与失败分析 |
| 工程化 | ★★★☆☆ | Docker/监控/CI/云部署不足 |
| 量化证据 | ★★☆☆☆ | 简历中大量 `[X]`，需要真实压测/评测数字 |
| 差异化 | ★★★★☆ | 项目三的受控执行架构 |
| 外企适配 | ★★★☆☆ | 缺英文材料、云经验、开源贡献 |
| 校招竞争力 | ★★★★☆ | 项目层面够强，仍需学校/实习/算法至少两项不拖后腿 |

### 8.2 分场景匹配

| 场景 | 匹配度 | 关键缺口 | 建议 |
|---|---|---|---|
| 国内大厂 AI 应用实习 | ★★★★☆ | 学校/实习/算法题；项目真实性与深度 | 项目够用，重点练算法与项目深挖，尽早投暑期实习 |
| 国内大厂校招 | ★★★★☆ | 同上，且更看实习经历与基础 | 争取一段大厂实习；项目二/三作为差异化 |
| 大型外企 AI Engineer | ★★★☆☆ | Coding、system design、英语、云/开源 | 项目能撑面试，但英文材料和算法是主门槛 |
| 外企 ML Engineer / 算法 | ★★☆☆☆ | 训练/微调/推理优化/ML 理论 | 项目二/三偏应用工程，不够算法岗 |
| 社招 1~3 年 | ★★☆☆☆ | 真实业务流量、上线运维、跨团队协作 | 单靠个人项目不够，需要工作内的生产实践 |

**判断**：

- 学校在目标院校名单内 + 有一段相关实习：这套组合在 AI 应用岗里**有竞争力**。
- 学校不占优、无实习：项目能帮你拿到部分面试，但头部大厂简历关仍有不确定性；开源、博客、竞赛、内推变得重要。
- 外企：项目相关性够，但主门槛是算法题、系统设计、行为面和英语；项目决定“有东西聊”，不决定“能过”。
- 社招：不够，必须有真实生产经验。

---

## 9. 项目一 / 项目三修改清单

### 9.1 项目一：同城探店平台

**定位**：证明后端基本功与高并发处理能力。对 AI 应用岗是“后端底子”的佐证，对后端岗是主项目。

**风险**

- 教程类项目辨识度高，差异化低。
- 简历写“独立完成后端架构设计与核心模块开发”，若基于公开教程，存在诚信风险。面试被问到时如实说明起点，重点讲自己的改造与排障。

**修改项**

- [ ] 用“问题 → 定位 → 优化 → 数据”重写项目 bullet，而不是功能列表。
- [ ] 补真实 JMeter 报告：脚本、机器配置、并发数、P99、错误率；报告放 `docs/`，README 放摘要表。
- [ ] 补监控：Prometheus + Grafana，或至少关键指标日志，证明知道上线后看什么。
- [ ] 加一个独特小功能（Geo 附近搜索、Feed 去重、秒杀失败补偿等），避免与教程完全一致。
- [ ] 对 AI 应用岗压缩到 2~3 条 bullet；对后端岗再展开。
- [ ] 若基于教程，简历改为“在开源教程基础上完成 X 改造”，不要写“独立完成”。
- [ ] 详细版中提到的异步下单/MQ 如果没实现，从简历删除，不要保留。

### 9.2 项目二：电商售后知识助手

见第 2 节 2.1~2.10。投递前额外确认：

- [ ] 分层评测跑出真实数字，并生成 `backend/evaluation/report.md`。
- [ ] Docker 部署 + 异步解析入库 + Provider 抽象 + 架构图 + demo 录屏/GIF。
- [ ] 安全：提示词注入、PII 脱敏、越权访问，至少有测试用例与防护说明。
- [ ] 英文 README / 英文项目描述（外企用）。
- [ ] 可选：加一个只读工具调用（查订单/物流），让简历出现 Agent/Function Calling 关键词。
- [ ] README 不写未实现的“查询重写”“重排序”；实现后再保留描述。

### 9.3 项目三：电商售后执行 Agent

**定位**：三项目里差异化最强的一个。对 AI 应用岗，它比项目二更能脱颖而出；对后端+AI 混合岗，Java 权威层 + 幂等 + 越权校验是很好的组合。

**风险**

- 目标过大（LangGraph + MCP + FastAPI + Spring Boot + Redis + MySQL + HITL + Trace + 评测），容易做成“每个都沾一点，每个都不深”。
- 若 MCP 实际用的是 Function Calling，简历不要写 MCP；若 Java 层没做，不要写 Java 权威层。
- “与项目一联动”若未真正打通，不要写“已打通”，写“设计上可对接”。

**修改项**

- [ ] 先做一条端到端最小闭环：发起退款 → Agent 生成 ActionProposal → 用户确认 → Java 权威层校验（幂等/越权/超窗/余额）→ 落库 → 状态更新。
- [ ] 四个演示场景：正常退款、越权操作他人订单、提示词注入、超过退款时效；每个都有预期行为与实际结果。
- [ ] 评测集 50~100 条，覆盖正常/越权/注入/超窗；指标含意图识别准确率、工具选择正确率、参数正确率、任务成功率、拒答率、P95、单次成本。
- [ ] Trace 落盘 + 回放：记录节点、Prompt、工具入参、模型输出、耗时、Token；面试能展示一条完整 trace。
- [ ] HITL 做成真的：高风险操作二次确认，确认前不落库，确认后有审计日志。
- [ ] Java 权威层尽量真做：复用项目一的 Spring Boot/Redis/MySQL、分布式锁、幂等键、事务。
- [ ] 时间不够时砍掉 MCP，保留 LangGraph + Function Calling + HITL + Java 校验 + 评测；完整小系统优于半成品大系统。
- [ ] 只有在真正联调后，才写“与项目一/项目二联动”。

---

## 10. 简历与 GitHub 呈现清单

### 10.1 简历策略

- [ ] 不三个项目平均用力；一页简历放不下三个 6 条 bullet 的项目。
  - AI 应用岗：项目二/三为主，项目一压到 2~3 条或放“其他项目”。
  - 后端岗：项目一为主，项目三的 Java 权威层展开，项目二作为 AI 加分。
  - 外企：项目二/三为主，英文描述，项目一可选。
- [ ] 每个项目开头一句话讲清“业务问题 + 方案 + 一个数字”。
- [ ] 数字必须有口径：评测集条数、baseline、绝对/相对提升、压测机器配置与并发数。
- [ ] 技术栈不写“或”：`Chroma / Qdrant / Milvus`、`DeepSeek / GPT / Qwen` 会显得只是罗列；写实际使用的组合。
- [ ] 诚信：项目一若基于教程，不写“独立完成”；项目二/三若使用 AI 辅助，确保每一行都能解释。

### 10.2 GitHub 呈现

- [ ] 仓库名 `LangChainRAG_VibeCoding` 改为更专业的名称，例如 `ecommerce-after-sales-rag`。
- [ ] 将 `.claude/` 移出公开仓库（本地保留或放私有 dotfiles 仓库），避免面试官把注意力放在 AI 工作流而不是项目本身。
- [ ] 根目录 `report.html` ~ `report3.html` 移到 `docs/stress-test/`，README 放摘要。
- [ ] README 补：架构图、功能截图/GIF、快速开始、评测结果表、设计取舍、扩容设计。
- [ ] 外企投递加 `README.en.md`。
- [ ] 三个项目独立仓库，各自有清晰 commit 历史与 README。
- [ ] 准备项目二问答 + 项目三退款确认/越权拦截的 demo 视频或 GIF。
- [ ] 补 CI（GitHub Actions）、测试、License；确认无密钥泄露。

---

## 11. 项目之外还要补的

| 项 | 重要性 | 说明 |
|---|---|---|
| 一段相关实习 | ★★★★★ | 大厂校招最看这个；项目替代不了实习 |
| LeetCode 200~300 | ★★★★★ | 校招/外企硬门槛，项目再好也绕不过 |
| CS 基础（OS/网络/DB/分布式） | ★★★★★ | 大厂八股 + 系统设计的基础 |
| 系统设计 | ★★★★☆ | 外企必考；国内大厂 AI 应用岗也常考 |
| 英语（外企） | ★★★★★ | 外企面试全英文；英文材料只是第一步 |
| 开源贡献 | ★★★☆☆ | 可把评测脚本抽成小开源项目 |
| 技术博客 | ★★★☆☆ | 写 RRF/重排序/拒答/Agent 安全，带来内推与面试话题 |
| 云部署（AWS/Azure/GCP） | ★★★☆☆ | 外企加分；至少把项目二/三部署到云上 |
| 竞赛/论文 | ★★☆☆☆ | 算法岗更重要；应用岗是加分项 |

**如果只能补一件项目之外的事：优先争取一段实习。** 再好的个人项目，也替代不了“在真实团队里交付过”的信号。

---

## 12. 求职准备优先级

### 12.1 只改三件事

1. **项目三做成可演示的端到端 MVP**：退款闭环 + HITL + Java 校验 + 四个安全场景 + 评测集。这是最大差异化。
2. **项目二评测数字跑出来**：写进 README 和简历，并能当场解释评测集构造与指标口径。
3. **补齐英文材料 + GitHub 呈现 + 算法/系统设计准备**。

### 12.2 时间线建议

| 阶段 | 内容 |
|---|---|
| 第 1~2 周 | 项目二 P0（拒答/引用/trace）+ 项目三最小闭环 |
| 第 3~4 周 | 项目二/三评测、Docker 部署、demo 录屏、README 重写 |
| 第 5~6 周 | 简历按岗位定制、开源/博客、开始投递 |
| 持续 | LeetCode、CS 基础、系统设计、英语（外企） |

---

## 13. 面试项目故事稿

> 以下是以本人第一人称、面向面试官的项目故事稿。先讲 60 秒版，观察面试官兴趣；需要展开时再讲 4 分钟版。不要背稿，按骨架讲。
>
> 所有 `[X]` / `[A]` 等占位符必须替换为真实数据；没有测出来的，改用定性表述，不要编造。

### 13.1 60 秒版（“简单介绍一下你的项目”）

> 我做了三个连在一起的项目，覆盖电商从交易到售后的链路。
>
> 项目一是本地生活电商平台，用 Redis Lua、Redisson 和数据库唯一索引解决秒杀超卖和一人一单，用多级缓存和 ZSet Feed 撑住高并发。
>
> 做完之后发现售后咨询量很大，于是做了项目二，一个售后 RAG 知识助手：BM25 + 向量双路召回、RRF 融合、Cross-Encoder 重排、阈值拒答，再做版本治理和分层评测，把 Recall@5 从 [A]% 提到 [B]%，幻觉率从 [C]% 降到 [D]%。
>
> 但知识助手只能回答不能执行，所以做了项目三，售后执行 Agent：模型只生成操作提案，高风险操作人工确认，最终校验和落库交给 Java 权威层，配合幂等、越权拦截和 Trace。
>
> 三个项目让我完整走了一遍从后端工程到 AI 应用落地的过程。

### 13.2 4 分钟完整版（面试官让你展开讲）

> 我这三个项目不是三个孤立的 demo，它们其实是同一个业务域里一步步长出来的。
>
> 最开始我做的是一个本地生活电商平台，类似同城探店。用户可以浏览商铺、抢团购券、发探店笔记、关注博主。这个项目让我第一次真正碰到高并发：秒杀的时候库存会超卖，同一个用户会重复下单；热点商铺详情把数据库打满；关注流用拉模式查得很慢。
>
> 我做了几件事：Redis Lua 把库存检查和扣减做成原子操作，Redisson 分布式锁加数据库唯一索引兜底一人一单；缓存用布隆过滤器、逻辑过期和随机 TTL 分别处理穿透、击穿、雪崩；Feed 用 ZSet 推模式加游标分页。压测之后，[X] QPS 下库存准确、订单零重复，P99 [Y] ms。这个项目把后端的高并发、缓存、分布式锁这些基本功打扎实了。
>
> 但做完之后我发现，交易完成不是终点，售后才是。退款政策、物流到哪了、优惠券能不能叠加，这类问题量很大，而且高度重复。于是我想做一个售后知识助手。
>
> 第一版就是很普通的 RAG：文档切块、向量检索、拼 Prompt。拿一批真实售后文档试了之后，三个问题很快暴露出来：型号、编号这种词向量召回不准；用户问知识库里没有的问题，模型会编；最要命的是效果没法量化——我改 chunk size、改 top_k，根本不知道是变好还是变坏。
>
> 所以第二版我做了四件事。
>
> 第一，召回从单路向量改成 BM25 + 向量双路，用 RRF 融合，再用 Cross-Encoder 精排。
>
> 第二，加拒答：重排序分数低于阈值就直接返回“暂未找到相关信息，建议联系人工客服”，不再让模型自由发挥。
>
> 第三，做数据治理：售后政策有新旧版本，我加了生效时间和版本元数据的硬过滤，还做了实体归一化，避免“团购券”“秒杀券”这种说法召回不到。
>
> 第四，搭分层评测：检索层看 Recall@5、MRR、NDCG，生成层看引用忠实度和幻觉率，端到端看 P95 和单次成本，并且跑了纯向量、混合召回、混合召回加重排序三组消融。最后 Recall@5 从 [A]% 提到 [B]%，幻觉率从 [C]% 降到 [D]%。
>
> 这个项目让我明白，RAG 的难点不是把链路搭起来，而是让效果可度量，让模型在不知道的时候敢说不知道。
>
> 再往后我发现，知识助手只能回答，不能执行。用户问完退款政策，下一步就是“那你帮我退了吧”。这就是第三个项目，售后执行 Agent。
>
> 这个项目最核心的设计，不是让模型更自主，而是给模型划边界。模型只做三件事：理解意图、做只读调查、生成一个操作提案。真正写数据库的动作不交给模型，而是走 ActionProposal：提案里带操作类型、参数、TTL 和内容哈希；高风险操作，比如退款、改地址，必须用户二次确认；确认之后交给 Java 权威层做最终校验——幂等、越权、超窗、余额，全部通过才落库。工具调用前会校验用户 ID 和订单归属，Redis SETNX 做幂等键，防止重复退款；提示词注入和越权操作都有专门的测试用例。整个链路有 Trace，记录每个节点的 Prompt、工具入参、模型输出、耗时和 Token，可以离线回放。评测集覆盖正常、越权、注入、超窗四类场景，看意图识别准确率、工具调用正确率和任务成功率。
>
> 所以这三个项目连起来是：项目一解决交易，项目二解决交易之后的“知道”，项目三解决交易之后的“做到”。我最大的收获是，AI 应用落地真正难的往往不是模型能力，而是当模型不可靠的时候，系统怎么保证安全、可评测、可运维。这也是我现在最想做的方向。

### 13.3 讲述节奏与三个钩子

**节奏建议**

| 时间 | 内容 |
|---|---|
| 0~20 秒 | 一句话总览：三个项目是同一条业务线上的三步 |
| 20 秒~1 分 | 项目一：只讲“高并发下怎么保证数据正确”，不要展开所有功能 |
| 1~2 分 | 项目二：重点讲“第一版失败 → 四个改造 → 评测结果”，这是故事转折 |
| 2~3 分 | 项目三：重点讲“为什么不让模型直接执行”，这是差异化 |
| 3~4 分 | 收尾：交易 → 知道 → 做到，落到“安全、可评测、可运维” |

**三个钩子（故意留白，引面试官追问）**

- 项目一：“高并发下，功能对不等于数据对。”
- 项目二：“拒答不是模型能力，是系统设计。”
- 项目三：“Agent 的关键不是让模型能调用工具，而是让它不能乱调用。”

面试官往哪个方向追问，就往哪个项目深挖；不要自己一次性把所有细节倒完。

### 13.4 诚实与防守

1. **项目一如果基于公开教程**
   被问到时直接说：“这个项目起点是店见的教程，我没有把它当成从零设计，但我做了 X/Y/Z 改造，并用压测定位了 A 瓶颈。” 这比硬撑“完全独立”安全得多，也能把话题引到真正做过的部分。

2. **项目三如果还没完全做完**
   不要把“计划做”讲成“已经做完”。说：“目前完成了 ActionProposal + HITL + 幂等校验，Java 权威层还在补；设计上已经想清楚 X。” 面试官更在意判断，而不是功能数量。

3. **指标没跑出来之前**
   不要编数字。可以说：“目前只有定性结果，严格评测是下一步要补的。” 一旦写了假数字，面试官追问评测集和口径时很难圆。

4. **AI 辅助写代码**
   如果被问到，坦白说：“我用 AI 辅助写代码，但架构、取舍、排障是我自己做的，每一段我都能解释。” 然后当场讲一个实际调试过的 bug，比任何辩解都有效。

### 13.5 三个必答追问

**“这三个项目哪个最难？”**

> 项目三最难。它的难点不在技术栈，而在边界设计：怎么让模型有能力，但不越权、不重复执行、不把资金操作交给一个不可靠的组件。项目二也难，难在评测——ground truth 怎么构造、幻觉率怎么定义，很容易自欺欺人。

**“哪个是你独立做的？”**

> 项目二和项目三是独立设计和实现的；项目一起点是公开教程，但核心改造、压测和优化是我自己做的。然后主动讲一个项目一里实际排查过的问题。

**“如果重做，你会怎么改？”**

> 项目二我会先建评测集再调参，而不是先改 chunk size；项目三我会先写权威层和威胁模型，再给 Agent 加能力；项目一我会更早补监控和故障演练，而不是等功能写完再压测。

### 13.6 按岗位调整

- **AI 应用岗**：项目二、项目三为主，项目一一句话带过。
- **后端岗**：项目一、项目三为主，项目二一句话带过；重点讲分布式锁、幂等、事务和状态机。
- **外企**：同一个故事，但用英文讲，弱化“店见”“DashScope”这类中国本土标签，强调 hybrid retrieval、evaluation、agent safety 这些通用概念。

### 13.7 待补材料

- [ ] 英文逐字稿（外企面试用）
- [ ] 三项目白板架构简图（面试时手画）
- [ ] demo 视频/GIF（项目二问答 + 项目三退款确认/越权拦截）

---

## 14. 变更记录

| 日期 | 内容 |
|---|---|
| 2026-11-23 | 创建本文档；完成改造前 git 存档（标签 + 分支，已推送远程）。 |
| 2026-11-23 | 补充三项目组合评估、项目一/三修改清单、简历与 GitHub 呈现清单、求职准备优先级。 |
| 2026-11-23 | 补充面试项目故事稿（60 秒版 / 4 分钟完整版 / 讲述节奏 / 诚实防守 / 必答追问 / 岗位调整）。 |
| 2026-11-23 | 补充代码级落地细节（故事 claim 对照、RAGResult/拒答、重排序接口、版本过滤 where、归一化接法、Trace 字段、评测口径、配置汇总与迁移、最小路径与不要做的事），并更新实施顺序与待确认事项。 |
| 2026-11-23 | 开始实施 P0：配置/迁移、拒答、引用字段、Trace、评测骨架（22 条 starter 集）、售后示例文档；92 个后端测试通过，前端构建通过。 |
| 2026-11-23 | 修复多模态：视觉模型改为 `qwen3-vl-plus`，改用 DashScope OpenAI 兼容端点以支持 base64 图片；内容审核（`data_inspection_failed`）不再报错，返回“图片内容不合规”。94 个后端测试通过，前端构建通过。 |
| 2026-11-23 | 扩展评测基准：新建 `benchmark/`，含 16 篇售后知识库文档和 60 条分层评测集；新增 `build_dataset.py`（gold 片段校验）与 `seed_benchmark.py`（支持 reset）；修复上传限流（429）和 `page_size` 上限问题。 |
| 2026-11-23 | 实现 action-intent guard：`guard.py` 规则优先 + 可选 LLM 兜底，覆盖动作/角色扮演/指令覆盖/提示词窃取/绕过；`query_rag` 检索前拦截，`unsafe` 字段贯通 DB/SSE/前端。 |
| 2026-11-23 | 实现版本元数据硬过滤：Document/chunk 增加 `doc_type/version/effective_from/effective_to/is_active`；Chroma `where` + BM25 按 scope 过滤；`versioning.py` 支持当前/旧版/草案/年份/对比问题；上传 API 与前端弹窗支持元数据；`metadata.json` 驱动 benchmark 导入。 |
| 2026-11-23 | guard + 版本过滤复测：正确拒答率 75%→100%（injection 6/6，0ms/0 token），v001 从 7 天修正为 15 天；hybrid MRR 0.910→0.955、忠实度 97.3%→100%、P95 3.27s→2.81s、tokens 下降 11.8%。详见 `项目测试数据.md`。 |
| 2026-11-24 | 建立 Hard Benchmark v2：`benchmark/v2/` 41 篇文档、135 chunks、100 条评测集；chunk 100 / 候选 20 / final 5；新增 Recall@20、HitRate@5、AllHit@5；版本解析支持 2024/2028 等指定年份。 |
| 2026-11-24 | Hard v2 基线：dense R@5 89.3% / R@20 100%；hybrid R@5 88.7% / R@20 98.8%；version_conflict R@5 33.3%~45.8%、R@20 91.7%~100%；hybrid 正确拒答 87.5%、忠实度 91.4%。候选召回充足、排序是瓶颈，适合接 P1 重排序。 |
| 2026-11-24 | 实现 P1 重排序：新增 `reranker.py`（DashScope TextReRank，默认 qwen3.7-text-rerank，异常回退 RRF）；`retriever` 支持 hybrid_rerank（top20→top5）；eval 新增 hybrid_rerank、预/后重排指标与 rerank fallback。Pilot：R@5 88.7→97.6、version 33.3→87.5、MRR 0.697→0.900、NDCG 0.748→0.910。 |
| 2026-11-24 | P1 完整评测：hybrid_rerank R@5 97.6%、R@20 98.8%、MRR 0.900、NDCG 0.910；正确拒答 100%、过度拒答 1.2%（仅 c040，R@20=0）、忠实度 92.6%（与 hybrid 93.8% 基本持平）；P50 1291→1588ms、Tokens +4.5%、rerank fallback 0。 |
