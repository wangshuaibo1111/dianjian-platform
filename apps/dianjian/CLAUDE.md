# CLAUDE.md — dianjian（项目一：同城探店平台）

> 本文件是 Claude Code 在本仓库的工作指南。
> 开始任何改造前，先读 [`docs/PROJECT_1_GAP_CHECKLIST.md`](docs/PROJECT_1_GAP_CHECKLIST.md)。
> 跨项目背景、目标规格和接口契约在 `D:\Code\portfolio-docs\`；本仓库只负责项目一（Java）。

## 1. 项目定位

同城探店平台：商铺浏览、团购券秒杀、探店笔记、点赞、关注、Feed 流推送。

在三个项目的叙事里，它是**交易/库存/订单的权威系统**：

```text
项目一（Java 交易） → 项目二（Python RAG 问答） → 项目三（Agent 执行）
```

本项目的核心卖点不是 CRUD，而是：

- **高并发秒杀**：Lua 原子扣库存 + 一人一单 + Redis Stream 异步下单 + Redisson 锁 + DB 兜底；
- **缓存治理**：穿透 / 击穿 / 雪崩；
- **Feed 推模式 + 游标分页**；
- **Redis 登录态**：Token + Hash + 自动续期。

## 2. 技术栈与运行

| 项 | 值 |
|---|---|
| Java | 1.8 |
| Spring Boot | 2.3.12.RELEASE |
| ORM | MyBatis-Plus 3.4.3 |
| DB | MySQL 5.7+（库名 `dianjian`） |
| 缓存 | Redis（Spring Data Redis + Lettuce） |
| 分布式锁 | Redisson 3.13.6 |
| 端口 | 8081 |

### 构建与测试

```bash
# 编译（跳过测试）
mvn -q -DskipTests package

# 跑测试（部分测试依赖本地 MySQL/Redis）
mvn test

# 启动
mvn spring-boot:run
```

### 初始化数据库

```bash
mysql -uroot -p -e "CREATE DATABASE IF NOT EXISTS dianjian DEFAULT CHARSET utf8mb4;"
mysql -uroot -p dianjian < src/main/resources/db/dianjian.sql
```

### 本地 Redis

```bash
docker run -d --name dianjian-redis -p 6379:6379 redis:7
```

### 配置说明

- `src/main/resources/application.yaml` 当前指向课程虚拟机（Redis `192.168.150.101`、MySQL `root`）。
- 本地开发请用 `application-local.yaml` 或环境变量覆盖；**不要把真实密码提交到仓库**。
- `RedissonConfig.java` 也硬编码了 Redis 地址，后续统一抽到配置。
- `SystemConstants.IMAGE_UPLOAD_DIR` 硬编码了课程 Nginx 目录，后续抽到配置。

## 3. 目录地图

```text
src/main/java/com/dianjian/
├── controller/    # /shop /voucher /voucher-order /blog /follow /user /upload /shop-type /blog-comments
├── service/       # 业务接口与 impl
├── mapper/        # MyBatis-Plus Mapper
├── entity/ dto/   # 实体与返回体（Result / ScrollResult / UserDTO）
├── config/        # MVC、MyBatis、Redisson、全局异常
└── utils/         # Redis 常量、登录拦截、缓存客户端、ID 生成、锁

src/main/resources/
├── application.yaml
├── db/dianjian.sql
├── seckill.lua
├── unlock.lua
└── mapper/VoucherMapper.xml
```

## 4. 关键业务链路

### 4.1 秒杀

```text
POST /voucher-order/seckill/{id}
  → VoucherOrderServiceImpl.seckillVoucher
  → seckill.lua（库存 + 一人一单 + 扣减 + XADD stream.orders）
  → VoucherOrderHandler（Redis Stream 消费）
  → createVoucherOrder（Redisson lock + DB stock > 0 + save）
```

### 4.2 缓存

```text
GET /shop/{id}
  → ShopServiceImpl.queryById
  → CacheClient.queryWithPassThrough / queryWithMutex / queryWithLogicalExpire
```

### 4.3 Feed 流

```text
POST /blog
  → BlogServiceImpl.saveBlog
  → 查询粉丝 → ZADD feed:{followerId} blogId timestamp

GET /blog/of/follow?lastId=&offset=
  → ZREVRANGEBYSCORE feed:{userId}
  → 游标分页（时间戳 + offset）
```

### 4.4 登录态

```text
POST /user/code     → Redis: login:code:{phone}
POST /user/login    → Redis Hash: login:token:{token}
任意请求            → RefreshTokenInterceptor 读取 authorization，刷新 TTL
```

## 5. Redis key 约定

| Key | 类型 | 用途 |
|---|---|---|
| `login:code:{phone}` | String | 验证码，2 分钟 |
| `login:token:{token}` | Hash | UserDTO，滑动过期 |
| `cache:shop:{id}` | String(JSON) | 商铺缓存 |
| `lock:shop:{id}` | String | 缓存重建互斥锁 |
| `lock:order:{userId}` | Redisson | 一人一单锁 |
| `seckill:stock:{voucherId}` | String | 秒杀库存 |
| `seckill:order:{voucherId}` | Set | 已下单用户 |
| `stream.orders` | Stream | 异步订单队列（消费组 `g1`） |
| `stream.orders.dlq` | Stream | 死信队列，重试 3 次仍失败的消息 |
| `blog:liked:{blogId}` | ZSet | 点赞用户 + 时间戳 |
| `feed:{userId}` | ZSet | 收件箱，Score=发布时间 |
| `follows:{userId}` | Set | 关注列表，用于 SINTER |
| `shop:geo:{typeId}` | Geo | 商铺地理索引 |
| `sign:{userId}:{yyyyMM}` | Bitmap | 签到 |

新增 key 必须：

1. 写进 `RedisConstants`；
2. 在本表补一行；
3. 说明 TTL 和一致性策略。

## 6. 当前状态（2026-11-30）

| 模块 | 已有 | 主要缺口 |
|---|---|---|
| 秒杀 | Lua + Stream + Redisson + DB 库存判断 + `uk_user_voucher` + 对账 | 已完成 500/1000 并发压测 |
| 缓存 | Cache Aside + 空值缓存 + BloomFilter + 热点逻辑过期 + 延迟双删 + 随机 TTL + Micrometer 指标 + 集成测试 | — |
| Feed | ZSet 推模式 + 游标分页 + 裁剪 1000 + Pipeline + 异步扇出 | 推送失败重试、冷收件箱清理 |
| 登录 | Token + Redis Hash + 刷新 + logout | 简历“Spring Session”表述与实际不一致 |
| 点赞/关注 | ZSet Top5 + Set SINTER + 关注唯一索引/幂等 | — |
| 运维 | 无 | README、Docker、Nginx、JMeter、集成测试 |

> 详细差距、优先级和验收方式见 [`docs/PROJECT_1_GAP_CHECKLIST.md`](docs/PROJECT_1_GAP_CHECKLIST.md)。
> 不要在没有压测数据时把 QPS / P99 / 缓存命中率写进简历。

## 7. Claude 在本仓库的工作规则

1. **先读 gap checklist，再改代码**。一次只做一个模块，不要同时改秒杀、缓存和 Feed。
2. **先读现有实现**，保留 API 路径和返回结构；课程前端可能依赖它们。
3. **并发正确性优先**：跨实例场景用 Redis Lua / 原子命令 / Redisson，不要用 JVM `synchronized` 代替分布式锁。
4. **事务边界要真实生效**：`@Transactional` 必须落在 Spring Bean 的 public 方法上；私有方法自调用不会开启事务。
5. **数据库兜底**：一人一单最终要靠唯一索引，不能只靠 Redis Set。
6. **配置不写死**：MySQL / Redis / Redisson / 上传目录都走配置；不提交密码。
7. **改完就验证**：
   - `mvn -q -DskipTests package`
   - 相关单测 / 集成测试
   - 并发改动跑 JMeter 或小脚本
8. **更新文档**：勾选 `docs/PROJECT_1_GAP_CHECKLIST.md`，把压测数字写进 `docs/MEASUREMENTS.md`（没有就新建）。
9. **不要改 LangChainRAG**：项目二在 `D:\Code\VibeCoding\LangChainRAG`，本仓库不包含 RAG 代码。
10. **不要提交** `target/`、`.idea/`、日志、真实密钥。

## 8. 跨项目文档（portfolio-docs）

统一放在 `D:\Code\portfolio-docs\`，只放文档，不放代码：

| 文档 | 用途 |
|---|---|
| `README.md` | 三个项目的边界、数据流、使用方式 |
| `project-1-spec.md` | 项目一的目标规格（本仓库的验收目标） |
| `project-2-spec.md` | 项目二 RAG 的架构、指标、已知限制 |
| `agent-api-contract.md` | 项目三 Agent 调 Java 权威层的 API 契约（草案） |

规则：

- 本仓库只实现项目一；RAG / Agent 的代码不要复制进来。
- 跨项目集成通过 HTTP API，不共享数据库写入权限。
- 读 `project-1-spec.md` 了解“要做什么”；读 gap checklist 了解“现在差什么”。

## 9. 完成定义（可以写进简历之前）

- [ ] `docs/PROJECT_1_GAP_CHECKLIST.md` 中 P0 项全部完成。
- [ ] JMeter 压测完成：并发数、QPS、P99、零超卖、零重复、缓存命中率有真实数字。
- [ ] `mvn test` 通过；关键并发场景有测试或压测证据。
- [ ] README 写清楚架构、启动步骤、Redis key、API。
- [ ] 没有硬编码密码、没有提交生成物。
- [ ] 简历里的每个数字都能在 `docs/MEASUREMENTS.md` 找到出处。
