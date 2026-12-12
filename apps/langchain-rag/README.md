# 📚 LangChain RAG 企业级知识库问答系统

基于 **LangChain + 阿里云通义千问** 的电商商品知识库智能问答系统。

## 功能特性

- 🔐 **用户认证**：注册/登录/JWT/修改密码，管理员权限隔离
- 📁 **知识库管理**：支持 PDF/Word/Excel/CSV/JSON/Markdown/TXT 上传，自动解析、分块、向量化
- 🤖 **RAG 智能问答**：混合检索（稠密+稀疏）+ Cross-Encoder 精排 + 父子块生成 + 阈值拒答 + 引用溯源，回答中展示知识库来源
- 🛡️ **安全与治理**：动作/注入意图拦截；文档版本元数据硬过滤，避免新旧政策串答
- 💬 **多用户多会话**：独立会话管理，历史记录持久化
- ⚡ **企业级优化**：语义缓存、流式输出、异步文档处理、API 限流

## 技术栈

| 层级 | 技术 |
|------|------|
| 前端 | React 18 + TypeScript + Ant Design 5 + Vite |
| 后端 | Python FastAPI + LangChain + LangChain Community |
| 数据库 | SQLite (SQLAlchemy) + ChromaDB (向量存储) |
| LLM | 阿里云通义千问（qwen-plus 文本 / qwen3-vl-plus 多模态） |
| Rerank | DashScope `qwen3.7-text-rerank`（Cross-Encoder） |
| Embedding | text-embedding-v4 (1024维) |

## 快速开始

### 前置要求

- Python 3.11+（推荐 Anaconda）
- Node.js 20+
- 阿里云 DashScope API Key ([获取地址](https://dashscope.console.aliyun.com/apiKey))

### 1. 配置

```bash
# 编辑 .env 文件，填入你的 API Key
DASHSCOPE_API_KEY=sk-your-api-key-here
```

### 2. 安装依赖

```bash
# 创建 conda 环境
conda create -n langchain-rag python=3.11 -y
conda activate langchain-rag

# 安装 Python 依赖
cd backend
pip install -r requirements.txt

# 安装前端依赖
cd ../frontend
npm install
```

### 3. 启动

```bash
# Windows 一键启动
start.bat

# 或分别启动：
# 终端1 - 后端 (http://localhost:8001)
cd backend && python run.py

# 终端2 - 前端 (http://localhost:5173)
cd frontend && npm run dev
```

### 4. 访问

- 前端：http://localhost:5173
- API 文档：http://localhost:8001/docs
- 默认管理员：`admin` / `123456`

## 项目结构

```
langchain-rag/
├── start.bat              # Windows 一键启动
├── .env                   # 环境变量配置
├── data/                  # 运行时数据（SQLite + ChromaDB + 上传文件）
├── backend/
│   ├── requirements.txt
│   ├── run.py
│   └── app/
│       ├── main.py         # FastAPI 入口
│       ├── config.py       # 配置管理
│       ├── database.py     # SQLAlchemy 异步引擎
│       ├── models/         # 数据库模型
│       ├── schemas/        # Pydantic 请求/响应
│       ├── api/            # API 路由
│       ├── services/       # 业务逻辑
│       ├── rag/            # RAG 核心模块
│       │   ├── embeddings.py   # 向量化
│       │   ├── vector_store.py # ChromaDB 封装
│       │   ├── retriever.py    # 混合检索 + hybrid_rerank
│       │   ├── reranker.py     # DashScope Cross-Encoder 精排
│       │   └── chain.py        # RAG Chain + 父子块上下文展开
│       └── utils/           # 工具函数（含父子块切分）
└── frontend/
    └── src/
        ├── pages/          # 页面组件
        ├── components/     # UI 组件
        ├── api/            # API 请求层
        └── stores/         # Zustand 状态管理
```

## 核心 RAG 链路

```
用户问题
  ↓ 安全意图拦截（动作/角色扮演/注入 → 固定拒答）
  ↓ 版本意图解析（当前 / 旧版 / 草案 / 指定年份）
  ↓ 混合检索（ChromaDB 稠密 + BM25 稀疏，均应用版本硬过滤）
  ↓ RRF 融合
  ↓ Cross-Encoder 精排（qwen3.7-text-rerank，top20 → top5 child）
  ↓ 父子块展开（child 命中去重 → 完整 parent，最多 5 块）
  ↓ 阈值拒答（低相关度直接返回固定话术，不调用 LLM）
  ↓ Prompt 组装（parent 上下文 + 历史 + 问题）
  ↓ 通义千问生成回答（标注引用来源 [ref:0]）
  ↓ 引用提取 & 返回给前端展示
```

## 服务化检索接口（供 Agent 调用）

新增 `POST /api/search`，只做检索、不做生成，供项目三 Agent 复用双路召回 / RRF / Cross-Encoder / 版本过滤。

```http
POST /api/search
X-Service-Token: <RAG_SERVICE_TOKEN>
X-Trace-Id: <可选>

{"query": "旧版退款政策", "top_k": 5, "mode": "hybrid_rerank", "version_mode": "auto"}
```

`visibility` 控制知识可见范围：

- `public`：客户 Agent 可检索；
- `internal`：内部知识，不进入客户 Agent 的候选池；
- 服务化 `/api/search` 默认 `public`（fail-closed），内部检索必须显式传 `internal`。

```json
{"query": "签收后多少天可以退货", "top_k": 3, "visibility": "public"}
```

可选 `source_prefixes`（文件名前缀白名单）用于把召回限定在某一业务域：

```json
{"query": "签收后多少天可以退货", "top_k": 3, "source_prefixes": ["POL-"]}
```

响应 `{query, mode, version_scope, hits, blocked, unsafe, reason, latency_ms}`；
每个 hit 含 `content`（child）、`parent_content`（parent）、`score`（final_score）、
`source/version/doc_id` 等。服务令牌未配置时 fail-closed 503。

## 服务化知识管理（供 Agent 管理后台）

Agent 管理后台通过服务令牌维护知识库，不需要 RAG 管理员密码：

```http
GET    /api/service/knowledge/documents?visibility=public|internal
POST   /api/service/knowledge/documents        (multipart)
DELETE /api/service/knowledge/documents/{id}
POST   /api/service/knowledge/documents/{id}/reindex
X-Service-Token: <RAG_SERVICE_TOKEN>
```

上传字段：`file`、`visibility`、`doc_type`、`version`、`effective_from`、
`effective_to`、`is_active`。服务令牌未配置时 fail-closed 503。

## 服务化视觉分析（供 Agent 使用）

```http
POST /api/service/vision/describe
X-Service-Token: <RAG_SERVICE_TOKEN>

{"question": "请分析这张订单截图", "images": ["data:image/png;base64,..."]}
```

返回 `{description, usage}`。用于商品图/订单截图的客观描述与 OCR；
不走知识检索，也不会直接执行退款。最多 2 张图，单张 8MB，内容审核失败返回 422。

## 评测结果（Hard Benchmark v2）

固定 41 篇文档 / 41 个父块 / 135 个子块 / 100 条评测用例；temperature=0，绕过缓存。

| 配置 | Recall@5 | Recall@20 | MRR | NDCG@5 | 正确拒答率 | 过度拒答率 | 引用覆盖率 | 忠实度 | 幻觉率 | P95 |
|---|---|---|---|---|---|---|---|---|---|---|
| dense | 89.3% | 100.0% | 0.682 | 0.729 | 100.0% | 0.0% | 82.1% | 96.4% | 3.6% | 3353 ms |
| hybrid | 88.7% | 98.8% | 0.697 | 0.748 | 100.0% | 1.2% | 83.1% | 95.2% | 4.8% | 3770 ms |
| **hybrid_rerank + 父子块 + 引用约束** | **97.6%** | 98.8% | **0.900** | **0.910** | **100.0%** | 2.4% | 92.7% | **97.6%** | **2.4%** | 4318 ms |

- 重排序解决排序瓶颈：R@5 88.7% → 97.6%，version 子集 33.3% → 87.5%。
- 父子块 + 引用约束/no-evidence 组合：忠实度 92.6% → 97.6%，幻觉率 7.4% → 2.4%，R@5 不变，Tokens +32%。
- 检索侧子块逐字不变；生成侧为组合改动，父子块单独上线时同口径 93.4% → 98.7%。
- 过度拒答 2.4%（c040 召回缺口 + c027 偶发 no-evidence）；引用覆盖率 92.7%。
- 详细数据与复现命令见 [项目测试数据.md](项目测试数据.md)。

## 支持的文档格式

- PDF (.pdf) — 产品手册、规格书
- Word (.docx) — 产品说明文档
- Excel (.xlsx) — 价格表、规格参数表
- CSV (.csv) — 商品数据批量导入
- Markdown (.md) — FAQ、知识库文章
- JSON (.json) — 结构化商品数据
- 纯文本 (.txt)
