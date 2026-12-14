# 店见项目交接与 Agent 协作指南

> 更新时间：2026-12-14  
> 目标读者：另一个桌面端 AI Agent / 新接手的开发者  
> 项目名：**店见**（技术名 `dianjian`）  
> 当前阶段：私有演示版本已具备完整功能，尚未接真实短信与真实支付。

---

## 0. 先读这一页

这个仓库不是一个单独项目，而是**三个独立项目 + 一个 Docker 联动栈**：

```text
项目一：店见前台 / Java 权威层
项目二：店见知识服务（RAG）
项目三：店见售后 Agent
联动：portfolio-demo（七容器）
```

最重要的架构原则：

```text
Java 是身份、订单、退款的权威层
Agent 只做理解、提案、人工协作
RAG 只做知识检索，不直接写业务数据
```

不要为了“看起来像一个大项目”而合并三个代码仓库。当前的服务化联动是刻意设计，不是临时妥协。

---

## 1. 代码位置

### 1.1 三个独立项目

| 项目 | 本地路径 |
|---|---|
| 店见前台 + Java 权威层 | `D:\Code\dianjian` |
| RAG 知识服务 | `D:\Code\VibeCoding\LangChainRAG` |
| 售后 Agent | `D:\Code\VibeCoding\ActionGateAgent\dianjian-agent` |
| 七容器联动 | `D:\Code\portfolio-demo` |
| 新 GitHub monorepo | `D:\Code\dianjian-platform` |

### 1.2 GitHub

```text
https://github.com/wangshuaibo1111/dianjian-platform
```

当前是私有仓库。服务器拉取需要 Deploy Key，或临时 Token，或改成 Public。

### 1.3 关键文档

| 文档 | 用途 |
|---|---|
| `三项目联动方案.md` | 整体联动设计、接口契约、历史决策 |
| `人工验收清单.md` | 人工验收步骤 |
| `自动化验收方案.md` | 自动化验收计划和问题清单 |
| `自动化验收报告-第一轮.md` | 已执行结果、P0/P1/P2/P3 记录 |
| `上线部署方案.md` | 私有演示上线、服务器、Caddy、备案 |
| `dianjian-agent改造为项目三-修改目标.md` | Agent 项目自身改造目标 |
| `项目三开源项目选型评估.md` | Agent 相关开源项目评估 |

---

## 2. 当前运行状态

七个容器当前均在运行：

| 服务 | 地址 | 当前状态 |
|---|---|---|
| 店见前台 | http://localhost:8082/ | 200 |
| Java API | http://localhost:8081/ | 200 |
| 售后门户 | http://localhost:8080/ | 200 |
| Agent API | http://localhost:8000/ | 200 |
| RAG | http://localhost:8001/ | 200 |
| MySQL | localhost:3308 | healthy |
| Redis | localhost:16380 | healthy |

演示账号：

```text
客户   13900000001
客服   13900000002
管理员 13800138000
```

演示环境登录验证码会自动填入。

> 验证码发送有 60 秒冷却，频繁测试时需要等待，或清理 Redis 中的 `login:code:cooldown:<phone>`。

---

## 3. 架构和数据流

```text
浏览器
  ├─ 店见前台 8082 ── Nginx ──> Java 8081
  └─ 售后门户 8080 ── Nginx ──> Agent 8000
                                   ├─ Java 8081（订单/退款权威层）
                                   └─ RAG 8001（知识检索）

Java 8081 ── MySQL 3308
Java 8081 ── Redis 6380/16380
Agent 8000 ── MySQL 3308（对话兜底）
Agent 8000 ── Redis 16380（短期记忆/令牌）
RAG 8001 ── 本地 Chroma/知识数据
```

注意：

- 浏览器不直接访问 Java 8081、Agent 8000、RAG 8001；
- 前端通过 `/api` 同源反代；
- 图片上传通过 Java uploads 卷，前台 `/blogs/**` 由 Nginx 直接提供；
- 生产/私有演示必须保持 `PORTAL_API_URL=`，否则历史图片的 Cookie 鉴权会失败。

---

## 4. 业务规则与不可破坏的契约

### 4.1 模型 A：客户、客服、管理员的边界

```text
客户
  只能看自己的订单/退款/图片
  只查公开知识库
  不能进入客服工作台或管理后台

客服
  客服工作台：审批退款、工单、内部知识搜索、客户图片
  不能进入管理员后台/系统运维
  不能审批自己发起的退款（四眼原则）

管理员
  管理账号、知识库、退款元数据、运行记录、审计
  不进入客服个案工作台
  不查看客户订单明细和聊天图片
```

后端角色校验才是防线，前端隐藏只是体验。

### 4.2 身份源

- Java `tb_user` 是统一身份源；
- Agent `external_id = dianjian:<javaUserId>`；
- Agent 是平台角色源，Java `tb_user.role` 是镜像；
- Agent 改角色后调用 Java `/api/agent/users/{id}/role` 同步；
- 统一登录/handoff 也会同步一次。

### 4.3 订单/退款

```text
订单状态：1 待支付 / 2 已支付 / 3 已核销 / 4 已取消 / 5 退款中 / 6 已退款
```

- 无理由退货窗口：7 天；
- 质量问题不套用 7 天窗口，进入人工审核；
- 退款由 Java 权威层执行，Agent 只创建提案；
- HITL：暂停图执行，客服批准/拒绝/要求补充信息；
- 客服不能审批自己的退款；
- 退款状态：REFUNDING → REFUNDED；
- Agent 有主动对账任务，默认 60 秒同步 Java `java_status`。

### 4.4 秒杀/优惠券

- Redis Lua 原子扣库存；
- 服务层校验活动开始/结束时间；
- 一人一单：Redis Set + DB 唯一索引；
- Redis Stream 异步建单；
- 失败重试 3 次后进入死信 `stream.orders.dlq`；
- 演示券：`900000000001`；
- 普通券没有下单接口，显示“到店核销/无需抢购”；
- 待支付订单可在订单页“模拟支付”。

### 4.5 知识可见性

- `visibility=public`：客户 Agent；
- `visibility=internal`：客服工作台内部搜索；
- RAG `/api/search` 使用服务令牌；
- 客户不能检索内部知识；
- 管理员知识库管理通过 Agent 后台调用 RAG 服务化接口。

---

## 5. 项目一：店见前台 / Java

### 5.1 关键目录

```text
D:\Code\dianjian
├── src/main/java/com/dianjian
│   ├── controller        # 用户/店铺/笔记/优惠券/订单
│   ├── agent             # 给 Agent 的权威接口
│   ├── service/impl      # 业务实现
│   ├── config            # MVC/缓存/秒杀/Redisson
│   └── utils             # 缓存/拦截器/Redis
├── src/main/resources
│   ├── db                # SQL 和 migration
│   ├── application.yaml
│   └── seckill.lua
├── frontend              # React 19 PC 前台
└── docs
```

### 5.2 前端页面

```text
/              首页（点评优先）
/shops         发现好店
/shop/:id      店铺详情（券/秒杀/笔记）
/blogs         探店笔记（热门/关注/我的）
/blog/:id      笔记详情（点赞/关注/放大图片）
/blog/edit     发布笔记（附近店铺/本地上传图片）
/profile       个人中心（签到/我的笔记）
/orders        我的订单（状态筛选/模拟支付/去售后）
```

### 5.3 最近重要修复

- 首页从“售后 Agent 门面”改为点评门面；
- 普通券不再误调秒杀接口；
- 增加演示秒杀券和库存初始化；
- 订单号按字符串返回，避免 JS 精度丢失；
- 管理接口只有 admin 可写；
- 秒杀校验活动时间；
- 店铺缓存兼容旧逻辑过期结构；
- 签到状态 + toast + 已签到禁用；
- 关注作者时回填最近笔记；
- 笔记本地上传、附近店铺经纬度选择；
- 笔记图片 Lightbox。

---

## 6. 项目二：RAG 知识服务

```text
D:\Code\VibeCoding\LangChainRAG
├── backend/app
│   ├── api             # auth/documents/search/service_knowledge/service_vision
│   ├── rag             # 检索、版本、visibility 过滤
│   └── main.py
├── frontend            # 独立前端（不纳入七容器门户）
├── data                # Chroma / 上传/样例
└── backend/tests
```

职责：

- 文档分块、索引、检索；
- public/internal 可见性；
- 服务间知识管理；
- 多模态图片描述；
- 不直接写 Java 订单/退款。

运行：

```bash
cd D:\Code\VibeCoding\LangChainRAG
python -m pytest -q
```

RAG 前端是独立开发界面，不是七容器统一门户的一部分，不需要为它增加第八个容器。

---

## 7. 项目三：售后 Agent

```text
D:\Code\VibeCoding\ActionGateAgent\dianjian-agent
├── api/main.py         # FastAPI、SSE、auth、admin、workbench
├── agents/             # supervisor/ticket/knowledge/guardrail...
├── java_client/        # Java 权威层客户端
├── auth/               # JWT、用户、Java token 存储
├── storage/            # SQLite 售后数据/附件/对账
├── knowledge/          # RAG/vision 客户端
├── frontend/src        # React 门户
└── test_*.py
```

### 7.1 前端角色视图

| 角色 | 页面 |
|---|---|
| 客户 | 在线客服 / 订单售后 / 会话记录 |
| 客服 | 客服工作台（退款申请/人工工单/内部知识） |
| 管理员 | 管理后台（概览/账号/知识库/退款记录/运行记录/操作审计） |

顶栏有「← 返回探店」按钮，指向 `VITE_SHOP_URL`，默认 `http://localhost:8082`。

### 7.2 最近重要修复

- 登录页/后端品牌改为店见；
- 会话列表 hover 显示删除，仅本机 localStorage 隐藏，不删服务端；
- 会话标题省略、滚动条靠右、无横向滚动；
- 聊天图片上传按钮改为 36×36 圆形 SVG；
- 历史图片跟随对应用户消息展示，不再单独顶部图库；
- 图片可点击 Lightbox 放大；
- 管理员概览显示 Agent/Java/RAG 服务状态；
- 知识库状态摘要和失败原因；
- 角色同步 Java；
- 退款主动对账。

---

## 8. 常用运行命令

### 8.1 启动七容器

```powershell
cd D:\Code\portfolio-demo
docker compose up -d
docker compose ps
```

### 8.2 健康检查

```powershell
(Invoke-WebRequest -UseBasicParsing http://localhost:8082/).StatusCode
(Invoke-WebRequest -UseBasicParsing http://localhost:8081/actuator/health).StatusCode
(Invoke-WebRequest -UseBasicParsing http://localhost:8080/).StatusCode
(Invoke-WebRequest -UseBasicParsing http://localhost:8000/health).StatusCode
(Invoke-WebRequest -UseBasicParsing http://localhost:8001/).StatusCode
```

### 8.3 构建

```powershell
cd D:\Code\dianjian
mvn -q -DskipTests package

cd D:\Code\dianjian\frontend
npm run build

cd D:\Code\VibeCoding\ActionGateAgent\dianjian-agent\frontend
npm run build

cd D:\Code\portfolio-demo
docker compose build dianjian-app agent portal
docker compose up -d
```

> Agent 前端改动后必须重建 `portal` 镜像；店见前端 dist 会被 Nginx 直接挂载。

---

## 9. 测试命令

### 9.1 Java

```powershell
cd D:\Code\dianjian
$env:DB_URL="jdbc:mysql://127.0.0.1:3308/dianjian?useSSL=false&serverTimezone=UTC&allowPublicKeyRetrieval=true"
$env:DB_USERNAME="root"
$env:DB_PASSWORD="root"
$env:REDIS_HOST="127.0.0.1"
$env:REDIS_PORT="16380"
$env:RUN_INTEGRATION_TESTS="true"
$env:AGENT_CONFIRM_SECRET="test-secret"
$env:AGENT_SERVICE_TOKEN="test-service"
mvn -q test
```

当前基线：42 tests，0 failures，1 skipped。

### 9.2 Agent

```powershell
cd D:\Code\VibeCoding\ActionGateAgent\dianjian-agent
D:\develop\anaconda3\envs\actiongate\python.exe -m pytest -q
```

当前基线：310 tests，2 个环境跳过。

### 9.3 RAG

```powershell
cd D:\Code\VibeCoding\LangChainRAG
D:\develop\anaconda3\envs\langchain-rag\python.exe -m pytest -q
```

当前基线：176 tests。

### 9.4 前端

```powershell
cd D:\Code\VibeCoding\ActionGateAgent\dianjian-agent\frontend
npm test
npm run build
```

### 9.5 E2E

```powershell
cd D:\Code\dianjian-platform
D:\develop\anaconda3\envs\actiongate\python.exe acceptance\run_e2e.py
```

当前基线：16/16。

---

## 10. 关键 API 速查

### Java

```text
POST /user/code
GET  /user/code/demo
POST /user/login
GET  /user/me
GET  /user/sign/status
POST /user/sign
POST /user/handoff/ticket

GET  /shop/{id}
GET  /shop/of/type
GET  /shop/of/name
GET  /shop/nearby?x=&y=

GET  /voucher/list/{shopId}
POST /voucher-order/seckill/{id}
GET  /voucher-order/list
POST /voucher-order/pay/{id}

POST /upload/blog
GET  /blogs/**（Nginx 静态）

GET  /api/agent/orders
GET  /api/agent/orders/{id}
POST /api/agent/refunds
POST /api/agent/refunds/delegated
POST /api/agent/users/{id}/role
```

### Agent

```text
POST /api/auth/unified/send-code
POST /api/auth/unified/login
GET  /api/auth/handoff
GET  /api/auth/me

GET  /api/orders
POST /api/refunds
GET  /api/refunds
GET  /api/workbench/refunds
POST /api/workbench/refunds/{id}/decision
POST /api/workbench/knowledge/search
GET  /api/admin/overview
GET  /api/admin/users
POST /api/admin/knowledge/documents
GET  /api/attachments/{id}
POST /api/chat/stream
```

### RAG

```text
POST /api/search
GET  /api/service/knowledge/documents
POST /api/service/knowledge/documents
POST /api/service/vision/describe
```

---

## 11. 修改代码时的硬约束

1. **不要恢复旧项目名**
   - 统一使用“店见 / dianjian”；
   - 不要重新引入任何旧项目名、旧品牌或旧数据库名。

2. **不要擅自删除数据库卷**
   - 禁止 `docker compose down -v`；
   - 演示数据和售后数据都在 volume/SQLite 中。

3. **不要提交真实密钥**
   - `.env` 已忽略；
   - `portfolio-demo/.env` 包含模型和服务密钥，不能进 Git；
   - `.env.example` 中的必填项为空，缺失时 Compose 应启动失败。

4. **不要绕过 Java 权威层**
   - Agent 不能自己把订单标记为已退款；
   - 退款必须走 Agent 提案 + 人工审核 + Java 执行；
   - 不要让 RAG 直接写业务数据库。

5. **不要破坏角色边界**
   - 客户只查 public；
   - 客服内部知识独立；
   - 管理员不进入个案工作台。

6. **保持同源 API**
   - 门户必须保持 `PORTAL_API_URL=`；
   - 历史图片依赖同源 Cookie；
   - 前端 `VITE_API_URL` 默认空。

7. **图片上传**
   - 文件写入 `/app/uploads` named volume；
   - Nginx 挂载 `dianjian_uploads`；
   - `/blogs/**` 直接提供静态读取，不依赖登录态。

8. **前端改动必须重建**
   - 店见前端：`npm run build`；
   - Agent 前端：`npm run build` 后重建 `portal`；
   - 只改源码不重建，浏览器看不到。

9. **测试**
   - 后端改动跑对应全量测试；
   - 跨项目改动跑 E2E；
   - 不把“已知失败”伪装成通过。

10. **Git**
    - 不擅自 force push / 重写历史；
    - 旧公开仓库/历史仍存在，清理需要用户确认；
    - MIT LICENSE 的原始版权署名保留。

---

## 12. 当前遗留事项

### 12.1 上线相关

- 尚未做真实短信；
- 尚未做真实支付/真实退款；
- 私有演示上线需要服务器、域名、访问保护、Caddy；
- 1 GiB 内存服务器不够，七容器建议 4 GiB；
- 中国大陆服务器 + 域名需要 ICP 备案；香港/新加坡可免备案。

### 12.2 可选技术优化

- RAG 前端独立界面未接入七容器（设计上不需要）；
- RAG 独立前端逐页面操作未做；
- 客服/管理员部分破坏性操作主要靠后端测试覆盖；
- 监控面板是服务状态级别，不是完整 Prometheus/Grafana；
- Agent 订单已经显示券标题；
- 退款主动对账已完成，但缺少更细粒度的告警。

### 12.3 演示数据

数据库中存在自动化验收产生的测试订单、退款、客服审批、测试账号。  
不要误以为它们是业务 bug；也不要随意清空，否则验收截图和演示会失效。

---

## 13. 常见问题排查

### 登录提示“验证码发送过于频繁”

等待 60 秒，或清理：

```bash
docker compose exec -T redis redis-cli -n 0 del login:code:cooldown:<phone>
```

### 签到按钮无法再次点击

这是设计行为；今天已签到。测试首次签到可清 Redis Bitmap 当前位。

### 门户登录后接口 404/401

检查：

```dotenv
PORTAL_API_URL=
```

并重新构建 `portal`。

### 历史图片不显示

检查：

- `PORTAL_API_URL` 是否为空；
- 图片请求是否同源 `/api/attachments/...`；
- 用户/附件归属；
- `dianjian_uploads` 卷是否挂载。

### Agent 前端改了但页面没变

```bash
cd D:\Code\portfolio-demo
docker compose build portal
docker compose up -d portal
```

然后浏览器 `Ctrl + Shift + R`。

### 店见前端改了但页面没变

```bash
cd D:\Code\dianjian\frontend
npm run build
```

Nginx 挂载 `frontend/dist`，无需重建容器，但需要硬刷新。

### 店铺详情空白/空对象

检查 Redis 旧 `cache:shop:*`，代码现在会识别旧逻辑过期外层并回源；如仍有问题，清理：

```bash
docker compose exec -T redis redis-cli -n 0 --scan --pattern 'cache:shop:*'
```

---

## 14. 给下一位 Agent 的工作方式

1. 先读本文件、`三项目联动方案.md`、`自动化验收报告-第一轮.md`；
2. 先检查容器和 Git 状态，不要直接改代码；
3. 修改前定位对应项目，不要跨项目复制粘贴；
4. 前后端改动后分别构建；
5. 后端改动跑对应测试，跨项目改动跑 `acceptance/run_e2e.py`；
6. 修改 UI 后用无头浏览器/截图确认；
7. 不要删除演示数据，不要 `down -v`；
8. 遇到需要重写 Git 历史、force push、真实支付/短信、上线操作，先向用户确认。

---

## 15. 快速判断“改哪里”

| 需求 | 修改位置 |
|---|---|
| 店铺/优惠券/订单/秒杀 | `D:\Code\dianjian` |
| 店见 PC 页面 | `D:\Code\dianjian\frontend` |
| RAG 检索/知识可见性 | `D:\Code\VibeCoding\LangChainRAG` |
| Agent 聊天/退款/HITL | `D:\Code\VibeCoding\ActionGateAgent\dianjian-agent` |
| Agent 门户页面 | `...\dianjian-agent\frontend` |
| 七容器/端口/环境变量 | `D:\Code\portfolio-demo` |
| 跨项目验收 | `D:\Code\dianjian-platform\acceptance` |
| 部署 | `上线部署方案.md` |

---

## 16. 交接检查清单

- [ ] 能打开 8082/8080；
- [ ] 三账号能登录；
- [ ] 客户可以下单/模拟支付/售后；
- [ ] 客服可以审批；
- [ ] 管理员可以看到服务状态；
- [ ] 图片上传/历史图片/放大正常；
- [ ] Java/Agent/RAG 测试通过；
- [ ] 没有提交 `.env`；
- [ ] 没有执行 `docker compose down -v`；
- [ ] 修改后已重建对应前端/镜像。

---

**最后原则：先理解数据流，再改代码；先跑测试，再说完成。**
