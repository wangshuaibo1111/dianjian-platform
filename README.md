# 店见 · 本地生活智能服务

一个把「本地生活发现 + 知识检索 + 售后 Agent」串起来的演示项目。

- **店见**：店铺发现、优惠券/秒杀、订单、探店笔记、签到与关注；
- **店见售后**：基于 LangGraph 的售后客服 Agent，支持人工审核（HITL）、退款提案与 Java 权威层执行；
- **店见知识库**：RAG 检索与多模态图片理解，为客户 Agent、客服工作台和管理员知识库提供知识服务；
- **一体化演示栈**：Docker Compose 启动七个服务，统一登录、统一数据、可完整走通「逛店 → 下单 → 售后」。

![店见首页](apps/dianjian/frontend/docs/home.png)

## 项目结构

```text
apps/
├── dianjian/          # Java 权威层 + React PC 前台
├── agents-on-duty/    # LangGraph 售后 Agent + React 售后门户
├── langchain-rag/     # FastAPI RAG 知识服务
└── portfolio-demo/    # 七容器联动编排
docs/
├── 三项目联动方案.md
└── 人工验收清单.md
```

## 已实现能力

### 店见前台

- 手机号 + 验证码登录；
- 发现好店：类型筛选、店名搜索；
- 店铺详情：优惠券、秒杀、该店笔记；
- 探店笔记：热门 / 关注 / 我的、点赞、关注作者、发布笔记；
- 个人中心：签到、我的笔记；
- 我的订单：状态筛选、模拟支付、进入售后 Agent；
- 秒杀成功/失败有可见 toast，订单号按字符串展示。

### 店见售后 Agent

- 客户聊天、订单查询、退款申请；
- 退款进入 HITL 人工审核；
- 客服工作台：退款审批、人工工单、内部知识搜索；
- 管理员：账号管理、知识库管理、运行审计；
- 统一登录与一次性 handoff，浏览器只持 Agent httpOnly JWT。

### 店见知识库

- 公开 / 内部知识可见性隔离；
- 文档上传、删除、重建索引；
- 政策、退款规则、物流 FAQ 等知识检索；
- 多模态图片描述，用于商品图/订单截图辅助理解。

## 快速启动

### 1. 构建 Java 权威层

```bash
cd apps/dianjian
mvn -q -DskipTests package
```

### 2. 构建前端

```bash
cd apps/dianjian/frontend
npm install
npm run build

cd ../../agents-on-duty/frontend
npm install
npm run build
```

### 3. 启动联动栈

```bash
cd apps/portfolio-demo
cp .env.example .env
# 按需填写模型/服务密钥
docker compose up -d --build
docker compose ps
```

访问：

| 服务 | 地址 |
|---|---|
| 店见前台 | http://localhost:8082/ |
| 售后门户 | http://localhost:8080/ |
| Java API | http://localhost:8081/ |
| Agent API | http://localhost:8000/ |
| RAG API | http://localhost:8001/ |

演示账号：

```text
客户   13900000001
客服   13900000002
管理员 13800138000
```

登录页在演示环境会返回验证码并自动填入。

## 测试

```bash
# Java
cd apps/dianjian
mvn test

# Agent
cd apps/agents-on-duty
python -m pytest -q

# RAG
cd apps/langchain-rag
python -m pytest -q

# Agent 前端
cd apps/agents-on-duty/frontend
npm test
npm run build
```

## 说明

- 仓库不包含 `.env`、SQLite 业务数据、向量索引和上传文件；首次启动会生成/导入种子数据。
- 生产环境必须关闭演示验证码、设置 `ALLOW_LOCAL_LOGIN=false`，并替换所有默认密钥。
- 退款最终由 Java 权威层校验与落库，Agent 只负责理解、提案和人工协作。
