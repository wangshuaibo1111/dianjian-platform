# 三项目联动演示栈

> 只放编排与文档，业务代码仍在三个独立仓库：
> `dianjian`（Java 权威层）、`LangChainRAG`（RAG）、`ActionGateAgent/agents-on-duty`（Agent）。

## 一键启动

```bash
cp .env.example .env
# 编辑 .env：填 OPENAI_* / DASHSCOPE_API_KEY，改掉所有 change-me 令牌

# 本机 Docker registry 拉取受限：Java 镜像使用预编译 jar。
# 先在本机打包（需要 dianjian conda 环境 / JDK8 + Maven）：
cd ../dianjian && mvn -q -DskipTests package && cd ../portfolio-demo

# 构建 dianjian React 前台（dianjian-web 挂载 frontend/dist）
cd ../dianjian/frontend && npm install && npm run build && cd ../../portfolio-demo

docker compose --env-file .env build
docker compose --env-file .env up -d

# 把 Agent 的售后政策同步到项目二知识库（否则远程 RAG 会答非所问）
python ../agents-on-duty/scripts/sync_policies_to_rag.py
```

> Java 镜像用已缓存的 `python:3.12-slim` 作为基础，构建时下载 Temurin 8 JRE
> 并拷贝 `target/*.jar`；RAG 镜像也使用缓存的 `python:3.12-slim`。
> 如果目标机器的 Docker registry 可用，可以把两个 Dockerfile 换回标准
> `maven` / `eclipse-temurin` / `python:3.11-slim` 多阶段构建。

| 入口 | 地址 |
|---|---|
| 统一售后门户 | http://localhost:8080 |
| dianjian 前台 | http://localhost:8082/ |
| Agent API 文档 | http://localhost:8000/docs |
| Java 权威层 | http://localhost:8081 |
| RAG 检索服务 | http://localhost:8001/docs |
| MySQL（调试） | 127.0.0.1:3308 |
| Redis（调试） | 127.0.0.1:16380 |

> 客户也可以从 dianjian 前台 http://localhost:8082/ 登录，
> 点「进入售后 Agent」通过一次性 handoff 免二次登录进入门户。

## 演示流程

1. 打开 http://localhost:8080，演示账号：
   - 客户：`13900000001`（role=user）——查订单、申请退款；
   - 客服：`13900000002`（role=agent）——审批退款；
   - 管理员：`13800138000`（role=admin）——管理后台：账号角色、审计、系统运维。
   `UNIFIED_LOGIN_DEMO=true` 会自动填入验证码。
2. 客户登录后，在 dianjian 侧创建/补齐一条已支付订单：
   ```bash
   docker compose exec -T mysql \
     mysql -uroot -p"${MYSQL_ROOT_PASSWORD:-root}" dianjian \
     < ../dianjian/scripts/demo-prepare.sql
   ```
   > 脚本默认客户手机号 `13900000001`；如需换号，改脚本里的 `@demo_phone`。
   > 同一手机号已经演示过退款时，`uk_user_voucher` 会阻止再建同券订单；
   > 换一个手机号（登录会创建新 Java 用户），或 `docker compose down -v` 重置演示数据。
3. 客户在「订单售后」查看 Java 订单；在聊天里问政策、申请退款。
4. 客服账号登录后直接进入「客服工作台」批准退款；**客户自己不能审批自己的退款**（403/409）。
   管理员登录后进入「管理后台」，负责账号角色、退款/工单元数据、审计和系统运维；
   **管理员不进入客服个案工作台，也不查看订单明细和客户聊天全文**，审批必须用客服账号。
   手工分配客服角色可在管理后台操作，或：
   ```bash
   docker compose exec -T agent python -c "from auth.database import init_database, set_user_role; init_database(); set_user_role('<客服用户名>', 'agent', actor_id='demo')"
   ```
5. 退款由 Java 权威层执行；约 60–70 秒后定时任务把订单置为「已退款」，客户退款列表会刷新为 `REFUNDED`。

容器版端到端脚本（从宿主机运行，自动用客户/客服两个账号走完整链路并设置客服角色）：

```bash
cd ../agents-on-duty
E2E_PROMOTE_MODE=docker E2E_MYSQL_PORT=3308 \
  conda run --no-capture-output -n actiongate python scripts/e2e_smoke.py
```

## 架构

```
portal(React) -> agent(FastAPI/LangGraph)
                   ├─ 知识类 -> langchain-rag /api/search（X-Service-Token）
                   ├─ 订单/退款 -> dianjian-app /api/agent/**（服务 token + 用户 token）
                   ├─ HITL 代执行 -> /api/agent/refunds/delegated（服务 token + 确认令牌）
                   └─ 本地：SQLite（提案/checkpoint）+ MySQL/Redis（记忆）
```

## 已验证

- 七个容器全部启动，Java/Agent/RAG/Portal/dianjian-web 健康检查 200。
- 容器版 E2E：客户登录 → Java 订单卡片 → 知识问答（`answer`）→ 退款提案 → 客服账号审批 → Java 退款 → REFUNDED；客户自批返回 403，后端职责分离校验生效。
- MySQL 8 使用 `STRICT_TRANS_TABLES,NO_ENGINE_SUBSTITUTION`（兼容 dianjian.sql 零日期）与 native password（兼容 Java connector 5.1）。
- 项目二运行时依赖补了 `rank_bm25`（原 requirements 漏列）。

## 说明

- `dianjian.sql` 与 Agent 迁移脚本在 MySQL 首次初始化时自动执行；
  已有 `mysql_data` 卷时不会重跑，需 `docker compose down -v` 重置。
- 项目二的 `data/chroma_db` 通过 bind mount 复用；没有索引时知识问答会拒答/降级。
- 没有配置 `DASHSCOPE_API_KEY` 时，项目二检索不可用，Agent 会返回「知识服务暂不可用，建议转人工」。
- 这是演示编排，不是生产部署：令牌、密码、支付回执都需替换为真实实现。
