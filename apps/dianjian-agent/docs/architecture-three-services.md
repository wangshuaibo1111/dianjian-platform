# 三项目联动架构

本文描述 dianjian（Java 权威层）、LangChainRAG（知识服务）和
dianjian-agent（Agent/门户）在 `portfolio-demo` 中的部署与调用关系。

## 1. 容器拓扑

```mermaid
flowchart LR
    B["浏览器"] --> P["portal<br/>Nginx :8080"]
    B --> W["dianjian-web<br/>Nginx :8082"]
    W --> J["dianjian-app<br/>Spring Boot :8081"]
    P --> A["agent<br/>FastAPI :8000"]
    A --> J
    A --> R["langchain-rag<br/>FastAPI :8001"]
    A --> M[("MySQL<br/>dianjian_agent / dianjian")]
    A --> D[("Redis<br/>会话 / 验证码 / Java token")]
    J --> M
    J --> D
    R --> C[("Chroma + SQLite<br/>项目二知识库")]
```

- 浏览器访问 portal（Agent 门户）和 dianjian-web（dianjian 最小前台）；不直接访问 Java/RAG。
- dianjian-web 的 `/api/*` 由 Nginx 代理到 Java 8081，用于登录和订单列表。
- Agent 是统一门户的 BFF：登录、订单、退款、工作台都在这里收口。
- Java 是订单/退款的权威层；RAG 是只读知识服务。
- MySQL 保存 Java 业务数据和 Agent 兜底存储；Redis 保存登录态、验证码、
  短期记忆和登录限流计数。

## 2. 统一登录

```mermaid
sequenceDiagram
    participant U as 浏览器
    participant A as Agent
    participant J as Java
    participant R as Redis
    U->>A: POST /api/auth/unified/send-code
    A->>J: POST /user/code
    J->>R: login:code:<phone> (2 min)
    A->>R: 演示环境读取验证码
    A-->>U: {sent, demo_code}
    U->>A: POST /api/auth/unified/login
    A->>J: POST /user/login
    J-->>A: Java token + 用户信息
    A->>J: GET /user/me
    A->>A: upsert external_id=dianjian:<javaUserId>
    A->>R: 加密保存 Java token
    A-->>U: Set-Cookie agent_token (httpOnly)
```

关键点：

- Java `tb_user` 是客户身份源；Agent `users` 保存角色档案，通过
  `external_id` 一对一关联。
- 浏览器只持 Agent JWT；Java token 留在服务端 Redis，供 Agent 调 Java 使用。
- 客服/管理员角色只在 Agent 维护；管理员可按手机号预置账号，首次统一登录绑定。

## 3. 退款 HITL 与代执行

```mermaid
sequenceDiagram
    participant C as 客户
    participant A as Agent
    participant W as 客服工作台
    participant J as Java
    C->>A: 聊天/页面申请退款
    A->>A: guardrail + ActionProposal
    A-->>C: 暂停，等待人工审核
    W->>A: 批准退款
    A->>A: 从 external_id 恢复 Java 用户 ID
    A->>A: 签发确认令牌(orderId + userId)
    A->>J: POST /api/agent/refunds/delegated
    Note right of A: X-Service-Token + 确认令牌<br/>不要求客户 Authorization
    J->>J: 校验确认令牌/归属/幂等/状态机
    J-->>A: REFUNDING + refundId
    A->>A: 记录 java_refund_id，恢复会话
    J->>J: 定时任务模拟支付回执
    J-->>A: REFUNDED（客户刷新可见）
```

- 批准前：Agent 只保存提案，不创建 Java 退款单。
- 批准后：确认令牌绑定订单与用户，Java 仍执行完整归属和状态机校验。
- 客户退出登录不会让已批准的退款无法执行；工作台失败可重试，幂等键防重复。

## 4. 服务边界

| 调用 | 鉴权 | 说明 |
|---|---|---|
| 浏览器 → Agent | Agent JWT（httpOnly Cookie） | 用户会话 |
| Java 前台 → Java | 用户 Java token | `/user/handoff/ticket` 签发一次性 ticket |
| 浏览器 → Agent `/api/auth/handoff` | 一次性 ticket | 换 Agent JWT Cookie 并跳门户 |
| Agent → Java `/api/agent/handoff/consume` | `X-Service-Token` | 原子消费 ticket，取用户与 Java token |
| Agent → Java `/user/*` | 无服务令牌（登录接口） | 统一登录代理 |
| Agent → Java `/api/agent/*` | `X-Service-Token` + 用户 Java token | 读订单/物流/退款 |
| Agent → Java `/api/agent/refunds/delegated` | `X-Service-Token` + 确认令牌 | 异步 HITL 代执行 |
| Agent → RAG `/api/search` | `X-Service-Token` | 只读检索，客户 Agent 固定 `visibility=public` |
| 客服工作台 → Agent → RAG | Agent JWT（agent）+ `X-Service-Token` | 内部知识搜索，固定 `visibility=internal` |
| 管理后台 → Agent → RAG | Agent JWT（admin）+ `X-Service-Token` | 知识库列表/上传/删除/重建索引 |
| Agent → RAG `/api/service/vision/describe` | `X-Service-Token` | 客户图片视觉分析/OCR |
| 浏览器 → Agent `/api/attachments/{id}` | Agent JWT | 图片所有者本人或客服可读 |
| Agent → MySQL/Redis | 内网连接 | 兜底存储/会话 |

## 5. 数据归属

| 数据 | 权威来源 | Agent 侧 |
|---|---|---|
| 客户身份/手机号 | Java `tb_user` | `external_id` 映射 + 手机号快照 |
| 角色/权限 | Agent `users.role` | 唯一权威 |
| 订单/退款状态 | Java `tb_voucher_order` / `tb_agent_refund` | 提案、投影、`java_refund_id` |
| 知识政策 | RAG 文档库（`visibility=public/internal` 隔离；`POL-*` 公开） | 本地 `knowledge_base/` 作为政策源文件 |
| 会话/工单/审计 | Agent SQLite | 唯一权威 |

## 6. 演示账号

| 角色 | 手机号 | 用途 |
|---|---|---|
| 客户 | `13900000001` | 聊天、查订单、申请退款 |
| 客服 | `13900000002` | 客服工作台、审批退款、处理工单 |
| 管理员 | `13800138000` | 管理后台、账号/角色、审计、系统运维 |

> 三个账号请使用独立浏览器 Profile；客户申请后即使用户退出，客服仍可完成
> 已批准退款的代执行。
