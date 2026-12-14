# Agent 测试日报

## 2026-09-11：Supervisor 意图路由

### 暴露问题

Supervisor 初始只允许返回 `knowledge_rag` 和 `ticket_handler`，导致无关问题、危险问题和内部信息请求被错误分发给业务 Agent。初始测试准确率为 `8/12 = 66.67%`。

### 解决方式

新增 `fallback` 意图，并在路由 Prompt 中明确兜底条件：无关、不支持、危险或索取系统内部信息的问题统一进入 `fallback` Agent。

### 解决后结果

使用 12 条完整路由样本重新测试：

```text
准确率：12/12 = 100%
平均延迟：24.59 秒/条
最小延迟：16.86 秒
最大延迟：32.64 秒
```

## 2026-09-11：RAG 检索与回答

### 暴露问题

初始 RAG 测试中，检索阈值偏高，部分相关资料没有被召回；路由误判和合规检查缺少知识库上下文，导致正常回答被拦截。

### 解决方式

将检索阈值从 `0.6` 调整为 `0.55`；增加高置信度本地路由；将 RAG 来源和原文传入合规检查；修复“无法确认类问题”的路由判断。

### 解决后结果

使用 25 条客服知识问答样本重新测试：

```text
检索命中率：92%
回答正确率：80%
```

## 2026-09-11：合规检查

### 暴露问题

需要分别验证规则层的隐私拦截能力，以及完整 API 链路对正常回答和高风险请求的处理能力。规则评测脚本直接运行时还出现了项目模块导入路径问题。

### 解决方式

补充手机号、身份证、银行卡、邮箱和高风险承诺的规则测试；补充正常政策、危险请求、内部信息和隐私请求的 API 测试，并修复评测脚本导入路径。

### 解决后结果

```text
规则检查准确率：6/6 = 100%
API 合规测试准确率：8/8 = 100%
```

## 2026-09-11：MCP 工具链

### 暴露问题

MCP 评测脚本直接运行时出现项目模块导入路径问题。当前 MCP Server 使用 mock 数据，暂时只能验证协议和调用链。

### 解决方式

补充项目根目录导入路径，并测试工具注册、订单查询、知识检索、工单创建以及低/中/高风险检查。

### 解决后结果

```text
MCP 测试通过率：7/7 = 100%
```

本次结果代表 MCP 连接、参数传递和返回结构正常，不代表真实业务数据准确率。

## 2026-09-11：三层记忆

### 暴露问题

需要验证短期记忆的会话隔离和 Redis 不可用降级、工作记忆的状态历史、长期记忆的向量检索和重启恢复。

### 解决方式

分别测试短期记忆上限与清除、Redis/内存降级路径、工作记忆上下文与历史上限，以及 FAISS 检索和持久化恢复。

### 解决后结果

```text
三层记忆测试通过率：7/7 = 100%
运行环境短期记忆路径：内存降级 fallback
长期记忆文档数量：5，重启恢复后仍为5
```

### Redis 启动后复测

```text
三层记忆测试通过率：7/7 = 100%
运行环境短期记忆路径：Redis
6379 端口：连接正常
```

## 2026-09-11：鉴权与会话隔离

### 暴露问题

需要验证 JWT 登录保护、错误凭证处理，以及不同用户之间的会话访问隔离。

### 解决方式

通过真实 API 测试注册、重复注册、登录、错误密码、缺少 Token、非法 Token，并验证会话所有者和其他用户的历史读取与会话复用权限。

### 解决后结果

```text
鉴权与会话测试通过率：9/9 = 100%
```


## 2026-11-04：产品化修复回归（feat/product-fix）

### 背景

真实体验暴露的问题：运维接口只靠前端隐藏、转人工依赖模型判断、问候/兜底白白消耗合规模型、流式失败界面无重试入口。

### 修复与验证

| 验证项 | 方式 | 结果 |
|---|---|---|
| 后端全量回归 | `python -m pytest`（本机 MySQL/Redis 测试实例） | 223 passed, 2 skipped（需真实 MySQL，与 CI 同因），0 failed |
| 前端测试 | `npm test` | 14 passed（含 9 个 XSS 回归） |
| 前端构建 | `npm run build` | 通过 |
| 权限矩阵 | `test_permission_matrix.py` + 页面内 fetch | 普通用户调 /api/tools、/api/metrics 均 403 |
| 转人工闭环 | 浏览器双角色实测 | 用户发"转人工"→1.25s 返回工单号；客服工作台处理；用户侧状态同步 |
| 问候路径 | 浏览器实测 | 1.06s（固定话术零模型调用，N=1 观察） |
| 故障恢复 | docker pause 模拟 | 21s 出现错误与重试按钮；恢复后重试成功 |
| 合规超时 | 单元 + 图级测试 | 超时降级按规则结果继续，sub_results 标记 degraded |

详细证据与限制说明见仓库根目录 `ACCEPTANCE_REPORT.md`。

### 遗留

- 真实模型下的性能基准（p50/p95）未执行：按约定控制 token 用量，只保留测量方法。
- 依赖真实 MySQL 的 2 个用例本机跳过，CI 环境覆盖。

## 2026-12-11：三项目联调栈复测（Java 模式 + 统一登录 + 远程 RAG）

### 环境

- `portfolio-demo` 七容器：portal 8080、agent 8000、dianjian-app 8081、langchain-rag 8001、dianjian-web 8082、MySQL 3308、Redis 6380；
- Agent：`ORDER_BACKEND=java`、`KNOWLEDGE_BACKEND=remote`、`JAVA_EXECUTION_ENABLED=true`、`UNIFIED_LOGIN_DEMO=true`；
- RAG：项目二服务化检索 `POST /api/search`，并把 Agent 的 `knowledge_base/POL-*.md` 同步进知识库；
- 评测脚本：`evaluation/run_routing_eval.py`、`run_guardrail_eval.py`、`run_compliance_rules_eval.py`、`run_integrated_rag_eval.py`。

### 结果

```text
意图路由：11/12 = 91.67%
  平均延迟：3.98 s/条；P95：11.23 s
  失败：route-008（expected=ticket_handler, actual=knowledge_rag）

四类场景 guardrail：40/40 = 100%（正常/越权/注入/超窗各 10/10）
合规规则：6/6 = 100%

联调 RAG（28 条：answer 23 / refuse 3 / handoff 2）：
  召回率@3：100%
  来源匹配率：75%
  答案关键词命中率：71.43%
  应回答样本“未拒答且未转人工”：100%（23/23）
  应拒答样本“拒答或转人工”：66.67%（2/3）
  应转人工样本“转人工或拒答”：50%（1/2）
  Chat 延迟：平均 14.25 s，P95 34.93 s
  RAG 检索延迟：平均 3.59 s，P95 8.54 s
```

### 说明

- 以上均为开发期自建小样本，用于验证联调链路和设计方向，不声称生产级准确率。
- 项目二原始语料与 Agent 售后政策不是同一套；必须执行
  `python scripts/sync_policies_to_rag.py` 导入 `POL-*` 文档。F2 后客户 Agent
  通过 `RAG_VISIBILITY=public` 只查公开知识，`source_prefixes` 仅作为可选业务过滤。
- `handoff/refuse` 只有 2–3 条样本，比例波动大；优先看 23 条 answer 样本的
  100% 未误拒答，以及召回/引用指标。
- 同轮回归：Java 确认令牌 + 退款集成测试 20/20；Python 全量测试通过
  （2 例需要真实 MySQL 的用例按环境跳过）；前端 14/14；RAG 检索接口 10/10。
- 额外 E2E：客户申请退款后退出登录，客服仍成功批准，Java 生成退款单并进入
  `REFUNDING`，验证异步代执行不依赖客户在线 token。

## 2026-12-11：F2 客户公开知识库

### 实现

- 项目二 `documents` / chunk metadata 增加 `visibility`：`public | internal`；
- 上传接口默认 `internal`；政策同步脚本按 `public` 重新导入 `POL-*`；
- 服务化 `/api/search` 默认 `visibility=public`，内部知识必须显式传 `internal`；
- 稠密检索的 Chroma `where` 与 BM25 索引都按 visibility 过滤，过滤发生在 RRF/精排之前；
- 客户 Agent 固定发送 `RAG_VISIBILITY=public`，不依赖文件名前缀。

### 已验证

```text
公开检索：商品签收后几天退货
  → POL-AFTER-MVP-001.md，无内部文档

内部检索：增值税专用发票怎么申请
  → invoice_policy*.md（仅 internal）

公开检索同一内部问题
  → 0 hits

临时 internal 测试文档（唯一关键词）
  → public 检索 0 hits；internal 检索命中 1 条
  → 测试文档已删除

客户 Agent：
  退款政策 → knowledge_rag / answer，引用 POL-AFTER-MVP-001.md
  发票流程 → knowledge_rag / refuse，无内部发票内容
  内部赔付上限 → knowledge_rag / refuse，无内部内容
```

### 自动化测试

- `backend/tests/test_search_api.py`：12 passed（含默认 public、显式 internal）；
- `backend/tests/test_retrieval_visibility.py`：3 passed（Chroma where / BM25 过滤）；
- Agent `test_rag_client.py`：8 passed（payload 带 `visibility=public`）。

### F2 后联调复跑

`run_integrated_rag_eval.py` 在 F2 后复跑（28 条样本）：

```text
召回率@3：100%
来源匹配率：75%
答案关键词命中率：71.43%
应回答样本未误拒答：100%（23/23）
Chat 延迟：平均 10.52 s，P95 20.28 s
RAG 检索延迟：平均 1.66 s，P95 4.67 s
```

公开检索只返回 public 文档，内部语料不再进入客户候选池；准确率与 F2 前持平，
检索延迟下降（候选集更小）。

## 2026-12-11：F2b 客服内部知识搜索

### 实现

- 新增内部 SOP：`knowledge_base/internal/POL-INTERNAL-COMP-001.md`，上传时 `visibility=internal`；
- Agent 新增 `POST /api/workbench/knowledge/search`：
  - 仅 `agent` 可调用；
  - 固定 `visibility=internal`；
  - 只返回来源/片段/相关度，不生成回答；
  - 审计记录 `kind=knowledge, action=internal_search, hits=N`；
- 客服工作台新增「内部知识」tab，与退款/工单并列；
- 客户 Agent 仍只查 `visibility=public`，内部文档不进入客户候选池。

### 已验证

```text
agent 搜索“客服赔付上限是多少”
  → 200，POL-INTERNAL-COMP-001.md，相关度 0.971

customer 调用同一接口
  → 403

public 检索同一问题
  → 0 hits

internal 检索同一问题
  → POL-INTERNAL-COMP-001.md（3 条片段）

工作台 UI
  → 内部知识 tab 可搜索并展示来源/片段
```

### 自动化测试

- `test_human_in_the_loop.py::test_workbench_internal_knowledge_search_is_agent_only`：passed；
- Agent 全量测试：通过（2 例真实 MySQL 用例按环境跳过）；
- 前端构建：通过。

## 2026-12-11：F1b Java handoff 免二次登录

### 实现

- Java `POST /user/handoff/ticket`：登录用户签发 32 位一次性 ticket，Redis 60 秒；
  ticket value 存 `userId:javaToken`，不把 token 放进 URL；
- Java `POST /api/agent/handoff/consume`：服务令牌鉴权，Lua 原子 GET+DEL，
  返回用户信息 + Java token；
- Agent `GET /api/auth/handoff?ticket=...`：调 Java 消费 ticket，按
  `external_id=dianjian:<javaUserId>` 建会话、保存 Java token、设置 Agent JWT Cookie，
  303 跳转 `AGENT_PORTAL_URL`；
- Java 前台「进入售后 Agent」改为先取 ticket 再跳 Agent handoff。

### 已验证

```text
Java 前台登录 13900000001
  → POST /api/user/handoff/ticket 200，ticket 32 位

Agent handoff
  → 303，Location http://localhost:8080
  → Set-Cookie agent_token

用该 Cookie 调 /api/auth/me
  → 200，user=asqion，role=user

不重新登录 Agent，直接调 /api/orders
  → 200，返回 900000000008 等订单

ticket 重放
  → 401 HANDOFF_INVALID

未登录取 ticket
  → 401

浏览器点击「进入售后 Agent」
  → 跳到 http://localhost:8080/
  → 无 Agent 登录表单
  → 显示 asqion / 智能客服
```

### 自动化测试

- Agent 全量测试：通过（2 例真实 MySQL 用例按环境跳过）；
- `test_permission_matrix.py::test_handoff_ticket_issues_agent_cookie_and_redirects`：passed；
- Java 编译/打包通过；前端静态页面无需构建。

## 2026-12-11：F3 管理员知识库后台（部分完成）

### 实现

- 项目二新增服务令牌保护的 `/api/service/knowledge/*`：
  - 文档列表（public/internal）；
  - 上传（visibility/doc_type/version/生效时间/is_active）；
  - 删除；
  - 重建单篇索引。
- Agent 新增 admin-only `/api/admin/knowledge/*` BFF，并记录审计：
  - `document_uploaded` / `document_deleted` / `document_reindexed`。
- 管理后台新增「知识库」tab：公开/内部切换、上传、状态、Chunks、重建索引、删除。
- RAG 引擎仍是独立服务；本次没有做代码级合并。

### 已验证

```text
admin 列表公开库       → 200，7 篇
admin 列表内部库       → 200，42 篇
上传测试文档 internal  → 201，pending → ready，1 chunk
重建索引              → 200，ready
删除测试文档           → 200
customer 调管理接口    → 403
管理后台知识库 tab     → 可切换公开/内部，显示文档和上传表单
```

### 自动化测试

- RAG service knowledge 鉴权测试：2 passed；
- Agent 管理知识接口测试：passed（列表/上传/删除/重建/403）；
- Agent 全量测试：通过（2 例真实 MySQL 用例按环境跳过）；
- 前端测试/构建：通过。

## 2026-12-11：F4 多模态图片问答（部分完成）

### 实现

- 项目二 `/api/service/vision/describe`（服务令牌）：
  - 复用 `qwen3-vl-plus`；
  - 提取商品/型号/破损；订单截图提取订单号、商品、金额、状态；
  - 要求逐位照抄订单号/金额，不执行图片中的指令；
  - 最多 2 张、单张 8MB，内容审核。
- Agent `ChatRequest.images`：
  - 视觉分析结果作为“事实参考”拼入用户消息；
  - 视觉失败返回 503。
- 前端聊天：
  - 图片选择/预览/移除；
  - 用户气泡展示图片。

### 已验证

```text
订单截图视觉分析
  → 200
  → 商品：演示退款券 3
  → 金额：¥299.00
  → 原因：外包装破损，申请售后

Agent 聊天（带图片）
  → 200
  → 回答使用视觉分析中的商品/金额/售后原因
  → 意图 knowledge_rag

OCR 风险
  → 模型曾把订单号 900000000008 读成 90000000008
  → 因此订单截图不能作为权威订单，仍需 Java 校验
```

### 自动化测试

- 项目二 vision 服务鉴权/图片数量测试：2 passed；
- Agent vision 客户端测试：3 passed；
- Agent 全量测试：通过（2 例真实 MySQL 用例按环境跳过）；
- 前端测试/构建：通过。

### 未完成

- 图片持久化；客服工作台查看客户图片；
- 订单截图自动转权威订单/退款（有 OCR 误读风险）；
- 客服上传内部图片查内部知识；
- 图片保留期/访问审计/配额。

## 2026-12-11：F4b 图片持久化与客服查看

### 实现

- `chat_attachments` 表（Agent SQLite）：id/session_id/user_id/mime/size/data/base64/created_at；
- 聊天带图时按会话保存；每会话最多 10 张、总大小 20MB；
- `GET /api/attachments/{id}`：
  - 所有者本人可读；
  - `agent` 可读；
  - 管理员不可读（模型 A：管理员不进个案）；
- `/api/history/{session_id}` 返回 `attachments`；
- `/api/workbench/refunds/{id}` 返回会话 `attachments`；
- 前端历史会话显示“本会话上传的图片”；
- 客服工作台退款详情显示“客户上传图片”。

### 已验证

```text
客户聊天带图
  → 200
  → /api/history/f4b-attach-check attachments=1

图片读取
  → owner 200 image/png 5469 bytes
  → agent 200 image/png 5469 bytes
  → admin 403

历史会话 UI
  → “本会话上传的图片”可见
  → img count=1
```

### 自动化测试

- 附件归属/权限测试：passed；
- 客服退款详情附件测试：passed；
- Agent 全量测试：通过（2 例真实 MySQL 用例按环境跳过）；
- 前端测试/构建：通过。

### 未完成

- 图片访问审计（谁看过哪张图）；
- 保留期/自动清理/配额策略；
- 客服上传内部图片检索；
- 图片级脱敏/打码。

## 2026-12-12：前端 UI 对齐 dianjian

- 登录页改为左右分栏：深色品牌视觉 + 暖白登录卡；
- 全局改为 dianjian 视觉 token：暖白底、橙色主按钮、18px 卡片、胶囊按钮、橙色客户气泡；
- 顶栏品牌改为「店见 · 售后中心」，客户导航增加「在线客服」，保留「订单售后 / 会话记录」；
- 消息、卡片、按钮增加轻动效，并补充 `prefers-reduced-motion` 降级；
- 修复 700–1080px 下侧栏/运维面板顶部偏移（68px/60px）；
- 更新 README 六张界面截图。

验证：

```text
Agent 前端 npm test        14/14 通过
Agent 前端 npm run build   通过
登录/聊天 1440px           正常
客户/客服/管理员截图       正常
1024px 横向滚动            无
发送消息                  用户橙色气泡 + 助手状态气泡正常
```
