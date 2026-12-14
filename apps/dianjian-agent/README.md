<div align="center">

# 店见售后

_一个能转人工、继续处理售后申请的 LangGraph 客服 Agent_

[![Python](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org)
[![LangGraph](https://img.shields.io/badge/LangGraph-orchestration-77C5A3)](https://langchain-ai.github.io/langgraph/)
[![React](https://img.shields.io/badge/react-19-61dafb)](https://react.dev)
[![Docker](https://img.shields.io/badge/docker-compose-2496ED)](https://docs.docker.com/compose/)

[快速开始](#-快速开始) · [看运行过程](#-一条消息如何流转) · [架构](#-系统架构) · [设计决策](#-设计决策-faq) · [测试](#-测试)

**简体中文**

</div>

---

## 📖 项目介绍

店见售后是一个可运行的客服 Agent 学习项目。它可以回答知识库问题、查询订单并受理退款申请；遇到需要人工判断的售后请求时，流程会暂停，交给客服审核，再根据审核结果继续处理。

用户可以查看订单和申请状态；客服可以在工作台查看交接信息、要求补充资料、批准或拒绝申请。项目适合想了解 Agent 编排、人工接管和故障恢复的开发者。

> **运行模式：**默认 `ORDER_BACKEND=local` + `JAVA_EXECUTION_ENABLED=false` 是纯演示（SQLite、不执行真实退款）；
> 配置 `ORDER_BACKEND=java`、`JAVA_EXECUTION_ENABLED=true` 后，订单与退款以 dianjian Java 权威层为准，
> HITL 批准会调用 `/api/agent/refunds`。知识问答可用 `KNOWLEDGE_BACKEND=remote` 走项目二。
> 生产使用前仍需完善支付对账、风控与权限体系。
>
> **登录页：**默认手机号+验证码（走 dianjian，需要 Java 8081 与 `DIANJIAN_REDIS_URL`）；
> 没启动 Java 时，点登录页底部「使用开发账号密码登录」进入本地账号。
> 生产设置 `ALLOW_LOCAL_LOGIN=false` + `VITE_ALLOW_LOCAL_LOGIN=false`，
> 后端拒绝本地注册/登录，前端隐藏开发账号入口；统一登录账号每次登录会同步手机号快照。

> [!TIP]
> **想深挖这个项目？** 完整版介绍在 [docs/project-intro.zh.md](docs/project-intro.zh.md)：
> 一条消息的 8 步完整旅程（带代码位置）· 技术选型对照表 · **面试官视角的 22 个问题与答题要点** · 三分钟开场话术。
> 可以从问题跳到相应代码，核查设计取舍。

## 📸 界面预览

| 登录 | 客户订单与售后 |
|---|---|
| ![登录](docs/images/01-login.png) | ![客户订单](docs/images/03-customer-orders.png) |

| 客服工作台 | 管理后台·账号管理 |
|---|---|
| ![客服工作台](docs/images/04-agent-workbench.png) | ![管理后台](docs/images/06-admin-accounts.png) |

## 🎯 已实现的能力

- **售后申请** —— 用户查看自己的订单（local 演示或 Java 权威层）、提交或撤回退款提案；重复请求通过幂等键处理。
- **Java 前台 handoff** —— Java 登录用户点「进入售后 Agent」后，用一次性 ticket 换取 Agent JWT，免二次登录；ticket 60 秒、单次使用。
- **人工客服工作台** —— 客服查看申请、会话和工具结果，批准、拒绝或要求用户补充信息。
- **暂停与恢复** —— 聊天中的退款申请进入人工审核；决定落库后恢复对应流程，恢复失败可在工作台重试。
- **异步退款代执行** —— 客服批准后，Agent 用确认令牌调用 Java 代执行接口；客户退出登录不影响已批准退款，Java 仍校验订单归属、幂等和状态机。
- **管理后台** —— 账号管理（显示手机号，支持新增/编辑/删除或停用）、角色管理、知识库维护（公开/内部文档上传/删除/重建索引）、按状态查看退款/工单元数据、Agent 运行明细（节点 / 工具 / 失败 / 降级）与审计日志（账号 / 角色 / 知识 / 合规 / 售后操作），并统计待处理与失败工单；不展示订单明细和客户聊天全文。
- **知识库问答** —— 售后/会员/物流等政策按版本、生效日期和发布状态管理；客户 Agent 只检索公开知识（`visibility=public`），内部知识不进入客户候选池；混合检索展示来源片段，检索不到或置信度不足时拒答并建议转人工。
- **客服内部知识搜索** —— 客服工作台独立「内部知识」tab，只查 `visibility=internal` 的 SOP/赔付规则；客户调用 403，内部文档不进入客户 Agent。
- **多模态图片问答** —— 客户可上传商品图/订单截图，Agent 复用项目二视觉服务提取商品、破损、订单号/金额等信息；图片按会话持久化，客服工作台可查看，客户/客服/管理员权限隔离；图片只作事实参考，订单仍以 Java 权威层为准。
- **业务编排与合规** —— Supervisor 分流请求，生成的业务回答经过规则和模型检查，未通过时重写或使用兜底话术。
- **工具与故障处理** —— MCP 调用失败时可使用本地备用工具；对话与工作上下文支持存储降级。
- **身份与可观测性** —— 账号、角色和会话归属校验；每个请求带 `X-Trace-Id`，记录节点/工具/模型调用、错误与降级原因；SSE 展示处理进度，管理员的系统运维面板展示 Agent 工具与指标。
- **测试与回归** —— 版本化评测套件（RAG / 路由 / 合规 / 售后 / Pi 对比），记录数据集与语料指纹、样本量、结果与失败案例；CI 含 Docker 构建/启动烟测。

## 🚀 快速开始

> [!TIP]
> 需要 Docker、一个 OpenAI 兼容的聊天模型，以及一个 embedding 服务——配置 `DASHSCOPE_API_KEY` 走阿里云原生接口，或留空复用 `OPENAI_BASE_URL` 走任何 OpenAI 兼容接口。首次启动会为 `knowledge_base/` 中的政策文档生成向量索引。

Embedding 服务故障时，知识库问答会提示暂不可用。启动时索引更新失败会保留原索引但暂停知识检索；服务恢复后需重启以重试建库。`/health` 展示最近一次观察到的知识库状态，并非对所有依赖的实时探测。

```bash
# 1. 配置环境变量
git clone https://github.com/wangshuaibo1111/dianjian-platform.git
cd dianjian-platform/apps/dianjian-agent
cp .env.example .env
#    编辑 .env，至少填写：
#    OPENAI_API_KEY / OPENAI_BASE_URL / MODEL_NAME
#    EMBEDDING 服务凭据（DASHSCOPE_API_KEY 或 OPENAI_BASE_URL）、
#    MYSQL_PASSWORD、JWT_SECRET_KEY
#    若 8080 已被占用，把 FRONTEND_PORT 改成 8081

# 2. 一键启动
docker compose up --build -d

# 3. 浏览器打开 http://localhost:8080（或设置的 FRONTEND_PORT）
#    注册账号后开始对话或查看订单
```

### 体验人工接管

演示建议用三个账号，职责分开：

- 客户：`13900000001`（role=user）——查订单、申请退款；
- 客服：`13900000002`（role=agent）——审批客户的退款；
- 管理员：`13800138000`（role=admin）——角色管理与审计。

1. 客户账号登录，打开「订单售后」查看订单；聊天中申请退款会进入退款审核队列。
2. 客服账号登录后打开「客服工作台」批准/拒绝退款；**同一账号不能审批自己发起的退款**（四眼原则）。
3. 发送「转人工 / 找人工 / 转接人工客服」等表达会**确定性**创建人工工单（不经过模型判断，秒级返回工单号），并在「订单售后 → 我的工单」中展示编号与状态。
4. 手工分配客服角色：管理员在「管理 → 用户角色」里设置，或在终端执行：
   ```bash
   docker compose exec -T agent python -c "from auth.database import init_database, set_user_role; init_database(); set_user_role('<客服用户名>', 'agent', actor_id='demo')"
   ```
   联调脚本 `scripts/e2e_smoke.py` 会自动完成客户/客服两个账号的登录与角色分配。

### 角色与权限

| 接口 | 未认证 | 普通用户 | 客服(agent) | 管理员(admin) |
|---|---|---|---|---|
| 聊天 / 订单 / 售后 / 我的工单 (`/api/tickets`) | 401 | ✅（仅本人数据） | ✅ | ✅ |
| 工作台只读（GET `/api/workbench/*`） | 401 | 403 | ✅ | ❌ 403 |
| 工作台写操作（退款审批/恢复/工单状态/回复） | 401 | 403 | ✅ | ❌ 403 |
| 工具列表 / 指标（GET `/api/tools`、`/api/metrics`） | 401 | 403 | ❌ 403 | ✅ |
| 工具调用 `POST /api/tools/call` | 401 | 403 | ✅ | ❌ 403 |
| 管理员接口 (`/api/admin/*`) | 401 | 403 | 403 | ✅ |
| 账号管理（`POST/PATCH/DELETE /api/admin/users`） | 401 | 403 | 403 | ✅ |

管理员是平台管理型角色：负责账号/角色、退款与工单元数据、审计、系统运维；**不进入客服个案工作台，也不查看订单明细和客户聊天全文**。业务审批请使用客服账号。

前端按角色隐藏无权入口（普通用户看不到管理/工作台/运维；客服看不到管理与运维；管理员看不到工作台和个人售后），但后端角色校验是真正的防线；回归测试见 `test_permission_matrix.py` 与 `test_human_in_the_loop.py`。工单归属认证身份，用户只能查询自己的工单。

> **职责分离（2026-12-09）**：退款发起人不能审批自己的退款；后端返回 409 `self_approval_forbidden`。
> 演示时请使用客户、客服、管理员三个账号，不要用一个账号走完整退款审批流程。

聊天中创建的申请会暂停 Agent 流程；售后页面直接创建的申请没有关联聊天线程。local 模式不会执行真实退款；java 模式批准后由 Java 权威层执行并推进状态机。角色设置与故障恢复说明见 [售后业务说明](docs/after-sales.md)。

管理后台中的角色变更和售后操作记录与业务写入保持事务一致；Agent 运行记录为尽力写入的元数据，仅覆盖启用后的执行，不包含聊天正文，合规命中只记录固定代码（如 `pii`、`forbidden_term`）而不落库原文。当前使用单机 SQLite，不能替代生产环境的完整审计系统。

## 🛠️ 后续方向

路线图阶段一至六均已合并。后续重点：

- 在真实模型与 embedding 下运行 Pi 与 LangGraph RAG 的对比，并补充断言级的引用/结论对应验证；
- 知识库发布与权限管理、真实业务系统接入；
- 保持 Pi 只作为知识问答实验，退款、审批、权限、幂等和审计继续由 LangGraph + FastAPI 负责。

具体计划见 [优化路线图](docs/optimization-roadmap.md)。

## 🔎 一条消息如何流转

试试这三个问题，观察界面显示的 Agent 节点：

| 你问 | 谁来接 | 你会看到 |
|---|---|---|
| 「商品签收后几天内可以退货？」 | 📚 知识库 RAG | FAISS 检索 → 合规通过 |
| 「查询我的订单」 | 🎫 业务办理 | MCP 工具调用 → 合规检查 |
| 「写一段小说」 | 💬 兜底应答 | 进入兜底节点 |

订单和退款申请在 local 模式下使用按账户隔离的演示数据；java 模式以 Java 权威层为准。询问「查询我的订单」可获取订单号；符合规则的订单可提交退款提案，进入人工审核。

演示规则：普通商品无理由退货须在签收后 7 天内申请；质量问题不套用该期限，进入人工审核。商品分类、时间或申请类型无法确认时也转人工。同一订单的待审核申请会防止重复创建；撤回后可以重新申请。接口与恢复细节见 [售后业务说明](docs/after-sales.md)。

<details>
<summary><b>不用 Docker，手动部署</b></summary>

```bash
# 后端（Python 3.12+，需要本机 MySQL 与 Redis）
conda env create -f environment.yml      # 环境名 actiongate
conda activate actiongate
uvicorn api.main:app --port 8000

# 前端
cd frontend && npm install && npm run dev   # http://localhost:5173
```

环境变量名见 [`.env.example`](.env.example)。本机还需启动 MySQL；Redis 不可达时可降级，但会增加访问 MySQL 的压力。

### 与项目一 / 项目二联动

- **Java 权威层**：`JAVA_BASE_URL` 指向 dianjian；`AGENT_SERVICE_TOKEN` 与 Java 侧一致。
  HITL 批准后调 `/api/agent/refunds` 执行退款；联调时设 `JAVA_EXECUTION_ENABLED=true`。
  订单数据源由 `ORDER_BACKEND` 控制：`java` 走 `/api/agent/orders`（推荐演示），
  `local` 保留原演示 SQLite（默认，单测用）。
- **RAG 知识服务**：`KNOWLEDGE_BACKEND=remote` 时走项目二 `POST /api/search`；
  `RAG_BASE_URL`（默认 8001）与 `RAG_SERVICE_TOKEN` 须与项目二一致。
  默认 `local` 保持原 FAISS 行为，便于单测和离线演示。
- **统一登录**：`AGENT_TOKEN_ENC_KEY` 用于加密保存用户 Java token；
  `UNIFIED_LOGIN_DEMO=true` 时 send-code 接口返回演示验证码，仅限本机。
- **端到端冒烟**：`scripts/e2e_smoke.py`（需 Java 8081 + Agent 8000 + dianjian MySQL 3307），
  覆盖统一登录、Java 订单、退款提案、HITL 批准、Java 退款与定时完成。
</details>

## 🏗️ 系统架构

> 三项目联动的容器拓扑、统一登录时序和退款 HITL 代执行流程，见
> [docs/architecture-three-services.md](docs/architecture-three-services.md)。

```mermaid
flowchart TD
    U["用户消息"] --> S{"supervisor_route<br/>意图路由"}
    S -->|"知识库问题"| K["knowledge_rag<br/>FAISS 检索问答"]
    S -->|"订单 / 工单"| T["ticket_handler<br/>MCP 工具调用"]
    S -->|"无关 / 危险"| F["fallback<br/>兜底应答"]
    K --> C{"compliance_checker<br/>规则 + LLM 合规检查"}
    T -->|"一般业务"| C
    T -->|"退款申请"| H["human_review<br/>等待人工审核"]
    H --> SYN
    F --> C
    C -->|"✓ 通过"| SYN["synthesize<br/>合成最终回答"]
    C -->|"✗ 不合规，重试 < 2 次"| R["rewrite<br/>带违规原因重写"]
    R --> C
    C -->|"重试耗尽 → 降级话术"| SYN
    SYN --> E(["END"])

    style R fill:#fdf6e7,stroke:#92600a
    style C fill:#eef3f8,stroke:#2f5d8a
```

## 🧠 三层记忆与降级

> [!NOTE]
> 对话、工作上下文和知识库是三种不同的记忆。下表也列出与它们配合的持久化数据。

| 数据 | 第一选择 | 兜底 | 寿命 |
|---|---|---|---|
| 对话历史 | Redis（30 min TTL） | MySQL → 进程内 | 短期 |
| 路由 / 合规上下文 | Redis（24 h TTL） | MySQL → 进程内 | 会话级 |
| 用户账户、会话归属 | SQLite | — | 永久 |
| LangGraph 断点 | AsyncSqliteSaver | 启动失败 | 持久化不可用时拒绝启动 |
| 工单幂等记录 | SQLite | — | 永久 |
| 订单 / 退款提案 | local: SQLite；java: Java 权威层 + 本地提案 | — | java 模式以权威层为准，SQLite 只存提案/投影 |

- MySQL 是兜底数据源 → **硬依赖**，启动自检失败直接拒绝启动
- Redis 是热缓存 → 运行中不可达时尝试 MySQL，再退进程内；内存兜底不跨进程或重启
- 所有落 MySQL 的上下文都带 `user_id` / `session_id`，可审计

#### 并发与多副本（A6/A7，已支持）

- **MySQL 路径原子合并**：上下文更新经 `merge_working_context` 在事务 + `SELECT ... FOR UPDATE` 行锁内完成，多 worker 并发写同一会话的不同字段不丢更新（含 gap-lock 死锁退避重试，`storage/mysql_store.py`）。
- **进程内副本仍按进程隔离**：它只是读取回退链的最后一环，一致性以 Redis/MySQL 层为准。
- **部署建议**：多 worker 部署配置 Redis 以共享缓存与登录限流计数；当前 compose 默认单 worker。
- 登录限流的 Redis 计数与进程内兜底计数互不相通，Redis 恢复后进程内计数视为清零。

## 🗂️ 项目结构

```
agents/          5 个 Agent + rewrite 重写节点
api/             FastAPI：同步 chat、SSE 流式、JWT 鉴权、工具与指标
memory/          short_term（对话）/ working_memory（路由状态）/ long_term（FAISS）
storage/         MySQL 兜底存储层
mcp_client/      MCP 客户端：重试 + 本地降级
mcp_tools/       MCP Server：订单、退款申请和工单等演示工具
tools/           本地备用工具 + 工单幂等存储
auth/            JWT + SQLite 用户库
tracing/         OpenTelemetry + Agent 指标
frontend/        React + Vite：会话管理、实时进度、轨迹标签、运维面板
evaluation/      9 个评测脚本（含四类场景 guardrail）+ locust 压测
```

## ❓ 设计决策 FAQ

<details open>
<summary><b>工单幂等键为什么用内容指纹，而不是请求 ID？</b></summary>
<br>
请求 ID 每次工具调用都变——防得住网络重试，防不住"用户再说一遍"。内容指纹让重复提交直接返回原单号，对客服场景这本来就是更好的体验。代价是同内容工单只收一次，这是有意取舍。
<br><br><code>agents/ticket_handler.py → build_idempotency_key</code>
</details>

<details>
<summary><b>为什么 MySQL 是启动硬依赖，Redis 却允许挂？</b></summary>
<br>
启动时 `self_check` 要求 MySQL 可用。运行中 Redis 读写失败会尝试 MySQL；若 MySQL 此时也失败，部分上下文暂存在进程内，重启后会丢失。
<br><br><code>storage/mysql_store.py → self_check</code>
</details>

<details>
<summary><b>LangGraph 的 checkpointer 为什么必须用 AsyncSqliteSaver？</b></summary>
<br>
一个真实的坑：所有 API 走 <code>ainvoke</code>/<code>astream</code>，同步的 SqliteSaver 不支持 async 方法——图能编译，第一次聊天就 <code>NotImplementedError</code>。教训：<b>图能 compile ≠ 能跑</b>，切 checkpointer 后必须用图级测试真正执行（见 <code>test_compliance_loop.py</code>）。
</details>

<details>
<summary><b>订单数据存在哪里？</b></summary>
<br>
local 模式：按账户隔离的 SQLite 演示数据，不连接真实订单/支付系统。
java 模式（`ORDER_BACKEND=java`）：订单来自 dianjian `/api/agent/orders`，退款由 Java 权威层落库；Agent 只保留提案与审计元数据。
</details>

<details>
<summary><b>流式为什么选 SSE 而不是 WebSocket？</b></summary>
<br>
客服对话以服务端单向推送为主。SSE 基于普通 HTTP、自动重连，而 <code>graph.astream(stream_mode="updates")</code> 天然就是事件生成器，两者严丝合缝。
</details>

<details>
<summary><b>合规检查为什么"规则先行，LLM 补充"？</b></summary>
<br>
正则检查可在本地快速识别常见 PII 和固定敏感词；命中时短路 LLM 审查。它可能误伤普通长数字，也无法覆盖所有表达，规则未命中时再交给 LLM 做语义检查。
<br><br><code>agents/compliance_checker.py → full_check</code>
</details>

## ✅ 测试

```bash
pip install -r requirements-dev.txt
DASHSCOPE_API_KEY=dummy-key-for-ci python -m pytest -q
```

自动化测试覆盖退款规则与幂等、人工接管与恢复、权限隔离、合规回路和知识库降级。图级测试使用假模型，不调用真实 LLM 或执行真实退款。

| 关注点 | 主要测试文件 |
|---|---|
| 退款规则、账户隔离、幂等 | `test_after_sales.py` |
| 人工接管、恢复、权限、并发 | `test_human_in_the_loop.py` |
| 知识库 Embedding 降级 | `test_embedding_degradation.py` |
| 合规检查与重写 | `test_compliance_loop.py` |
| 运维接口权限矩阵、登出吊销 | `test_permission_matrix.py` |
| 确定性转人工、工单闭环、跨用户隔离 | `test_handoff_tickets.py` |
| 合规超时/异常降级、固定话术跳过 | `test_compliance_resilience.py` |
| ActionProposal、guardrail、Java 客户端、统一登录 | `test_action_proposal.py`、`test_guardrail.py`、`test_java_client.py`、`test_java_refund_execution.py`、`test_java_order_backend.py`、`test_unified_auth.py` |
| RAG 服务化客户端 | `test_rag_client.py` |

> [!NOTE]
> MySQL 不可达时，依赖真实 MySQL 的用例会显式跳过；CI 使用独立 MySQL 服务运行这些用例。运行聊天和首次建索引需要有效的模型服务配置。

<details>
<summary><b>端到端评测</b></summary>

`evaluation/` 下 9 个脚本对着运行中的服务实测：路由准确率、RAG 质量、合规拦截、
MCP 弹性、记忆一致性、鉴权安全，以及 locust 压测。用法见各脚本头部注释。

其中 `run_guardrail_eval.py` 是**确定性四类场景评测**（不调用 LLM）：
正常 / 越权 / 注入 / 超窗各 10 条，直接执行 `agents.guardrail` 的 8 条规则。
当前结果见 [results/guardrail-results.json](evaluation/results/guardrail-results.json)。
</details>

## 🛠️ 技术栈

| 层 | 技术 |
|---|---|
| 编排 | LangGraph · LangChain |
| 服务 | FastAPI · Uvicorn · SSE |
| 工具协议 | MCP (Model Context Protocol) |
| 存储 | MySQL 8 · Redis · SQLite · FAISS |
| 前端 | React 19 · Vite · 原生 SSE |
| 可观测 | OpenTelemetry · 自研 Agent 指标 |
| 质量 | Pytest · GitHub Actions · Locust |
| 部署 | Docker Compose · Nginx |

## 📈 真实评测记录

开发过程中对每个子系统做过参数化调优并留有[完整评测日报](docs/test-record.md)（2026-09-11），关键数字：

| 子系统 | 调优动作 | 调优前 | 调优后 |
|---|---|---|---|
| 意图路由 | 新增 `fallback` 意图，兜底条件写入路由提示词 | 66.67%（8/12） | **100%**（12/12），均延迟 24.59s/条 |
| RAG 检索 | 检索阈值 0.6 → 0.55；RAG 来源传入合规检查；补高置信度本地路由 | — | 命中率 **92%**，回答正确率 **80%**（25 样本） |
| 合规检查 | 补 PII/承诺类规则；RAG 上下文传入 LLM 审查 | — | 规则 **6/6**，API 链路 **8/8** |
| MCP 工具链 | 修复评测脚本导入路径 | — | **7/7**（验证协议与调用链，非数据准确性） |
| 三层记忆 | — | — | **7/7**。注意：当时只验证了降级与恢复过程"不崩溃"，未断言故障期数据在恢复后仍可见、Redis 也不会自动回切——这两点（数据可见性/回切）直到 2026-10-26 修复后才由回归用例真正覆盖 |
| 鉴权与会话 | 注册/重复注册/错误凭证/跨用户会话隔离 | — | **9/9** |
| 四类场景 guardrail | 新增 40 条确定性用例（正常/越权/注入/超窗），直接跑 8 条规则 | — | **40/40（100%）** |

> [!NOTE]
> 这些是**开发期自建样本集**上的结果，样本量小（12–40 条），用于验证设计方向而非声称生产级准确率——评测脚本与样本集在 [evaluation/](evaluation/) 可复跑。local 模式订单为本地数据，java 模式以 Java 权威层为准；MCP 结果代表链路正确而非业务数据准确。

**2026-12-11 联调栈复测**（Docker 七容器（含 dianjian 最小前台）、Java 模式、统一登录、远程 RAG）：
路由 **11/12（91.67%）**；guardrail **40/40**；合规规则 **6/6**；
联调 RAG 28 条样本召回 **100%**、来源匹配 **75%**、答案关键词 **71.43%**，
23 条应回答样本全部未误拒答；Chat 延迟平均 14.25 s、P95 34.93 s。
完整记录见 [docs/test-record.md](docs/test-record.md)。

## 📄 License

[MIT](LICENSE) © 2026

> 2026-12-12：前端视觉已对齐 dianjian（暖白底、橙色主色、胶囊按钮、18px 卡片、分栏登录、轻动效）。

## License

MIT License. The original copyright notice is retained in `LICENSE`; modifications and the 店见 rebranding are Copyright (c) 2026 Asqion. See `NOTICE`.
