# dianjian P0 改造计划（modify.md）

> 生成日期：2026-11-30
> 依据：`CLAUDE.md`、`docs/PROJECT_1_GAP_CHECKLIST.md`、`D:\Code\portfolio-docs\project-1-spec.md`，以及当前 `master` 分支实现。
> 状态：计划稿，**尚未修改任何业务代码**。
> 原则：按“秒杀正确性 → 缓存 → Feed”推进；一次只做一个模块；每项必须有验收证据。

---

## 0. 目标、范围与关键发现

### 0.1 目标

把当前店见代码改造成 `project-1-spec.md` 描述的同城探店平台，先完成 P0：

- 秒杀：零超卖、一人一单、订单/库存最终一致、Redis key 丢失可恢复；
- 缓存：穿透/击穿/雪崩有防护，更新后缓存最终一致，命中率可测；
- Feed：收件箱 ≤ 1000，游标分页不重不漏，1 万粉丝推送不拖垮发布接口；
- 横切：logout、配置外置、README、JMeter 与测量记录。

### 0.2 优先级定义

| 级别 | 定义 |
|---|---|
| P0 | 不做就无法通过 spec 验收，或会造成超卖/丢单/重复单/500/数据不一致 |
| P1 | 影响质量、指标或面试叙事，但不阻塞主链路 |
| P2 | 清理、优化、可观测性增强 |

### 0.3 不在本次范围

- 不引入 Kafka / RocketMQ：Redis Stream 已够，面试重点是把取舍讲清楚；
- 不引入 Spring Cloud / 微服务；
- 不引入 Spring Session：保留“Token + Redis Hash + 拦截器续期”，改简历表述；
- 不引入 Caffeine 本地缓存：spec 标题写“多级缓存”，但验收项只到 Redis 层，避免过度设计；
- 不引入 Flyway：本次用手工 migration + README 说明，后续再自动化；
- 不把 RAG / Agent 代码放进本仓库。

### 0.4 关键发现：checklist 未覆盖或未写清的 P0 缺陷

下表中的 1–5 是 `docs/PROJECT_1_GAP_CHECKLIST.md` 完全没列的；6–7 checklist 有提，但代码现状比描述更严重。**不先修，后面压测数字没有意义。**

| # | 位置 | 问题 | 后果 |
|---|---|---|---|
| 1 | [VoucherOrderServiceImpl.java:92](src/main/java/com/dianjian/service/impl/VoucherOrderServiceImpl.java#L92)、[:121](src/main/java/com/dianjian/service/impl/VoucherOrderServiceImpl.java#L121) | `XACK` 用的是 `"s1"`，但读取的是 `stream.orders` | 消息永远留在 pending-list；一旦进入 `handlePendingList`，同一条消息被无限重处理 |
| 2 | [VoucherOrderServiceImpl.java:68-127](src/main/java/com/dianjian/service/impl/VoucherOrderServiceImpl.java#L68-L127) | 全项目没有 `XGROUP CREATE` | 新 Redis 上 `XREADGROUP` 直接报 `NOGROUP`；外层 catch 进入 pending-list 后又报错 → 消费者空转，订单不落库 |
| 3 | [seckill.lua:17](src/main/resources/seckill.lua#L17) | 库存 key 缺失时 `GET` 返回 false，`tonumber(false)` 为 nil，`nil <= 0` 抛 Lua 错误 | 接口 500，不是“库存不足”业务错误 |
| 4 | [VoucherOrderServiceImpl.java:61-66](src/main/java/com/dianjian/service/impl/VoucherOrderServiceImpl.java#L61-L66) | `@PostConstruct` 启动非 daemon 单线程 + `while(true)`，无停止钩子 | `mvn test` / 应用关停可能挂起 |
| 5 | [CacheClient.java:161-164](src/main/java/com/dianjian/utils/CacheClient.java#L161-L164) | `queryWithMutex` 没拿到锁也在 `finally` 里 `unlock` | 删掉别的线程刚拿到的锁；当前未启用，但启用前必须修 |
| 6 | [VoucherOrderServiceImpl.java:147](src/main/java/com/dianjian/service/impl/VoucherOrderServiceImpl.java#L147) | `createVoucherOrder` 是私有方法 + 内部调用，`@Transactional` 不生效 | 扣库存与写订单不是一个事务，失败会丢库存/重复扣减 |
| 7 | [ShopServiceImpl.java:76](src/main/java/com/dianjian/service/impl/ShopServiceImpl.java#L76) | 事务提交前删缓存 | 读请求可能在“删缓存 → 提交”之间把旧值重新写回，TTL 内一直脏 |

### 0.5 checklist 已列、本次要完成的 P0

| 模块 | checklist 项 |
|---|---|
| 秒杀 | DB 唯一索引 `uk_user_voucher`、订单创建事务边界、Redis 库存对账/重建 |
| 缓存 | 热点商铺逻辑过期、Guava BloomFilter |
| Feed | 收件箱裁剪 1000、修复 `count=2` |
| 登录 | logout |
| 运维 | 配置外置、README、JMeter 脚本与结果 |

---

## 1. 改造总览

| 阶段 | 内容 | 预计 | 主要产出 |
|---|---|---|---|
| 0 | 可运行与可验证基线 | 0.5 天 | 配置外置、docker-compose、migration 目录 |
| 1 | 秒杀正确性 | 2.5–3 天 | Stream 闭环、事务、唯一索引、对账、压测 |
| 2 | 缓存 | 2 天 | Bloom、逻辑过期、一致性、TTL 抖动、指标 |
| 3 | Feed | 1 天 | 分页修复、裁剪、Pipeline、游标测试 |
| 4 | 横切 P0 收口 | 1 天 | logout、README、JMeter 汇总、checklist |

总计约 **7–7.5 个工作日**。每个阶段完成后才进入下一阶段。

---

## 2. 文件改动清单

> 这是“所有需要改动的文件”的总表；详细做法见后面的阶段章节。
> 新增 Redis key 必须写进 `RedisConstants`，并在 `CLAUDE.md` 第 5 节 key 表补一行。

### 2.1 构建、配置与本地环境

| 文件 | 类型 | 改动内容 | 优先级 |
|---|---|---|---|
| `pom.xml` | 改 | 增加 Guava（Java 8 兼容）、`spring-boot-starter-actuator`、Testcontainers（test scope） | P0/P1 |
| `src/main/resources/application.yaml` | 改 | MySQL/Redis 全部改环境变量占位；增加 `dianjian.*` 配置；actuator 只暴露 health/metrics | P0 |
| `src/main/resources/application-local.example.yaml` | 新 | 本地 MySQL/Redis 示例，不提交真实密码 | P0 |
| `.gitignore` | 改 | 忽略 `application-local.yaml`、`results/`、`logs/`、`*.log`、JMeter 结果 | P0 |
| `docker-compose.yml` | 新 | MySQL 5.7 + Redis 7（`appendonly yes`），挂载 `dianjian.sql` | P0 |
| `src/main/java/com/dianjian/DianJianApplication.java` | 改 | 加 `@EnableScheduling`（或单独 `SchedulingConfig`） | P0 |
| `src/main/java/com/dianjian/config/RedissonConfig.java` | 改 | 不再硬编码地址/密码，改读 `spring.redis.*` | P0 |
| `src/main/java/com/dianjian/utils/SystemConstants.java` | 改 | 删除 `IMAGE_UPLOAD_DIR` 硬编码，改配置注入 | P0 |
| `src/main/java/com/dianjian/controller/UploadController.java` | 改 | 上传目录改读 `dianjian.upload.dir` | P0 |

### 2.2 秒杀

| 文件 | 类型 | 改动内容 | 优先级 |
|---|---|---|---|
| `src/main/java/com/dianjian/utils/RedisConstants.java` | 改 | 新增 `STREAM_ORDERS_KEY`、`STREAM_ORDERS_GROUP`、`STREAM_ORDERS_DLQ`、重试/消费者前缀等常量 | P0 |
| `src/main/resources/seckill.lua` | 改 | 库存 nil 保护；stream key 改 ARGV 传入；`XADD MAXLEN ~` | P0 |
| `src/main/java/com/dianjian/service/impl/VoucherOrderServiceImpl.java` | 改 | 修 ACK key；消费组创建；生命周期；pending 重试/死信；调用事务 Bean；锁外置 | P0 |
| `src/main/java/com/dianjian/service/impl/SeckillOrderTxService.java` | 新 | `@Transactional` 创建订单：查重 → 扣 DB 库存 → 写订单 | P0 |
| `src/main/java/com/dianjian/dto/SeckillOrderCreateResult.java` | 新 | `SUCCESS / DUPLICATE / NO_STOCK` 枚举 | P0 |
| `src/main/java/com/dianjian/config/SeckillStreamLifecycle.java` | 新 | `SmartLifecycle`：建消费组、启动/停止消费者 | P0 |
| `src/main/java/com/dianjian/service/impl/SeckillReconcileService.java` | 新 | 启动 + 定时对账：库存 key、已购 Set 从 DB 重建；不一致告警 | P0 |
| `src/main/java/com/dianjian/service/impl/VoucherServiceImpl.java` | 改 | 新增秒杀券时，Redis 库存写入改到事务提交后 | P0 |
| `src/main/resources/db/migration/V20261130_01__add_uk_voucher_order.sql` | 新 | `uk_user_voucher(user_id, voucher_id)`；先查重，不自动删数据 | P0 |
| `src/main/resources/db/migration/V20261130_02__add_uk_follow.sql` | 新 | `uk_user_follow(user_id, follow_user_id)` | P1 |
| `src/test/java/com/dianjian/seckill/SeckillLuaTest.java` | 新 | Lua 四个分支：缺 key/库存 0/重复/成功 | P0 |
| `src/test/java/com/dianjian/seckill/SeckillOrderTxTest.java` | 新 | 成功、重复、库存 0、模拟写失败回滚、唯一键冲突 | P0 |
| `src/test/java/com/dianjian/seckill/SeckillConcurrencyTest.java` | 新 | 500 线程库存 100；同用户 10 并发 | P0 |
| `src/test/java/com/dianjian/seckill/SeckillReconcileTest.java` | 新 | 删库存 key/已购 Set 后恢复 | P0 |
| `jmeter/seckill.jmx` | 新 | 500/1000 并发、同用户并发、token CSV | P0 |
| `scripts/gen-tokens.sh` | 新 | 批量登录并生成 JMeter token CSV | P0 |
| `scripts/reset-seckill.sh` | 新 | 重置库存、订单、Redis 秒杀 key（仅本地） | P0 |

### 2.3 缓存

| 文件 | 类型 | 改动内容 | 优先级 |
|---|---|---|---|
| `src/main/java/com/dianjian/utils/CacheClient.java` | 改 | 逻辑过期冷启动/空值语义；互斥锁所有权；TTL 抖动；命中指标；锁 token + `unlock.lua` | P0/P1 |
| `src/main/java/com/dianjian/utils/ShopBloomFilter.java` | 新 | Guava BloomFilter：启动加载、`mightContain`、新增 `put`、定时重建、加载失败 fail-open | P0 |
| `src/main/java/com/dianjian/config/CacheProperties.java` | 新 | 热点商铺白名单、TTL 抖动、Bloom 参数 | P0 |
| `src/main/java/com/dianjian/service/impl/ShopServiceImpl.java` | 改 | `queryById` 路由（Bloom → 热点逻辑过期 / 普通 pass-through）；启动预热；`saveShop`；更新后删缓存 | P0 |
| `src/main/java/com/dianjian/service/IShopService.java` | 改 | 新增 `saveShop(Shop)` | P0 |
| `src/main/java/com/dianjian/controller/ShopController.java` | 改 | 新增商铺改调 `shopService.saveShop`，保证 Bloom 同步 | P0 |
| `src/main/java/com/dianjian/event/ShopUpdatedEvent.java` | 新 | 商铺更新事件 | P0 |
| `src/main/java/com/dianjian/event/ShopCacheEvictListener.java` | 新 | `AFTER_COMMIT` 删缓存 + 延迟 500ms 二次删除 | P0/P1 |
| `src/test/java/com/dianjian/cache/CacheClientTest.java` | 新 | pass-through、空值、逻辑过期、互斥锁所有权 | P0 |
| `src/test/java/com/dianjian/cache/ShopCacheIntegrationTest.java` | 新 | Bloom 拦截、热点过期单回源、更新后删除、TTL 分散 | P0 |
| `jmeter/shop-detail.jmx` | 新 | 热点商铺、不存在 ID 穿透压测 | P0 |

### 2.4 Feed

| 文件 | 类型 | 改动内容 | 优先级 |
|---|---|---|---|
| `src/main/java/com/dianjian/service/impl/BlogServiceImpl.java` | 改 | `count=2` 改 10；推送单时间戳；`ZREMRANGEBYRANK 0 -1001`；Pipeline 分批；粉丝只查 `user_id`；空结果返回空 `ScrollResult` | P0 |
| `src/main/java/com/dianjian/utils/RedisConstants.java` | 改 | 新增 `FEED_MAX_SIZE`、`FEED_PAGE_SIZE`、`FEED_PUSH_BATCH` | P0 |
| `src/main/java/com/dianjian/config/FeedProperties.java` | 新（可选） | 分页大小、收件箱上限、Pipeline 批量 | P0 |
| `src/main/java/com/dianjian/service/impl/FollowServiceImpl.java` | 改 | 关注幂等（先查后插 + 唯一索引兜底） | P1 |
| `src/test/java/com/dianjian/feed/FeedPaginationTest.java` | 新 | 同时间戳 25 条，10/10/5 不重不漏 | P0 |
| `src/test/java/com/dianjian/feed/FeedTrimTest.java` | 新 | 1500 次推送后 ZCARD=1000 | P0 |
| `jmeter/feed.jmx` | 新 | 1 万粉丝发布笔记/首页加载 | P1 |
| `scripts/load-follows.sql` | 新 | 构造 1 万粉丝测试数据 | P1 |

### 2.5 登录态

| 文件 | 类型 | 改动内容 | 优先级 |
|---|---|---|---|
| `src/main/java/com/dianjian/controller/UserController.java` | 改 | 实现 `logout`：读 `authorization`，删除 `login:token:{token}` | P0 |
| `src/main/java/com/dianjian/service/IUserService.java` | 改 | 新增 `logout(String token)` | P0 |
| `src/main/java/com/dianjian/service/impl/UserServiceImpl.java` | 改 | 实现 logout；清理 `UserHolder` | P0 |
| `src/test/java/com/dianjian/auth/LogoutTest.java` | 新 | 登录 → logout → 受保护接口 401 | P0 |

### 2.6 文档、压测与收口

| 文件 | 类型 | 改动内容 | 优先级 |
|---|---|---|---|
| `README.md` | 新 | 架构、启动、API、Redis key 表、migration、压测结果、已知限制 | P0 |
| `docs/MEASUREMENTS.md` | 改 | 填入秒杀/缓存/Feed 的真实数字；补环境说明 | P0 |
| `docs/PROJECT_1_GAP_CHECKLIST.md` | 改 | 勾选 P0，补“证据/指标”列 | P0 |
| `CLAUDE.md` | 改 | 新增/变更 Redis key 同步到第 5 节表 | P0 |
| `D:\Code\portfolio-docs\project-1-spec.md` | 改（可选） | 如果决定保留 `feed:{userId}`，同步 spec 的 `feed:inbox:` 表述 | P1 |
| `modify.md` | 新 | 本文件 | — |

---

## 3. 阶段 0：可运行与可验证基线（0.5 天）

### 0.1 为什么先做

当前 [application.yaml:11-14](src/main/resources/application.yaml#L11-L14) 指向 `192.168.150.101`，[RedissonConfig.java:16](src/main/java/com/dianjian/config/RedissonConfig.java#L16) 硬编码密码，[SystemConstants.java:4](src/main/java/com/dianjian/utils/SystemConstants.java#L4) 硬编码 `D:\lesson\nginx...`。不先外置，本地和压测都跑不起来。

### 0.2 配置外置

- [ ] `application.yaml` 改环境变量占位：

```yaml
spring:
  datasource:
    url: ${DB_URL:jdbc:mysql://127.0.0.1:3306/dianjian?useSSL=false&serverTimezone=UTC}
    username: ${DB_USERNAME:root}
    password: ${DB_PASSWORD:}
  redis:
    host: ${REDIS_HOST:127.0.0.1}
    port: ${REDIS_PORT:6379}
    password: ${REDIS_PASSWORD:}
    database: ${REDIS_DATABASE:0}

dianjian:
  upload:
    dir: ${UPLOAD_DIR:./uploads/}
  cache:
    hot-shop-ids: []
    ttl-jitter-seconds: 300
    bloom:
      expected-insertions: 10000
      fpp: 0.01
  feed:
    page-size: 10
    max-size: 1000
    pipeline-batch: 500
  seckill:
    stream-key: stream.orders
    group: g1
    consumer-prefix: c1
    max-retry: 3
    dlq-key: stream.orders.dlq
```

- [ ] `RedissonConfig` 改读 `spring.redis.host/port/password/database`；密码为空时不要 `setPassword`。
- [ ] `UploadController` 三处 `SystemConstants.IMAGE_UPLOAD_DIR` 改注入 `dianjian.upload.dir`；删除常量硬编码。
- [ ] 新增 `application-local.example.yaml`，`.gitignore` 加 `application-local.yaml`。
- [ ] `.gitignore` 加 `results/`、`logs/`、`*.log`、`jmeter/data/*.csv`。

验收：`grep -rE "192\.168\.|D:\\\\lesson|password\s*:\s*[^$]" src/main` 无命中；本地 compose 能启动应用。

### 0.3 本地依赖

- [ ] `docker-compose.yml`：

```yaml
services:
  mysql:
    image: mysql:5.7
    environment:
      MYSQL_ROOT_PASSWORD: root
      MYSQL_DATABASE: dianjian
    ports: ["3306:3306"]
    volumes:
      - ./src/main/resources/db/dianjian.sql:/docker-entrypoint-initdb.d/01-dianjian.sql:ro
  redis:
    image: redis:7
    command: ["redis-server", "--appendonly", "yes"]
    ports: ["6379:6379"]
    volumes:
      - redis-data:/data
```

- [ ] README 写清楚：首次启动自动执行 `dianjian.sql`；migration 需手工执行（或部署脚本按顺序执行）。

### 0.4 Migration 目录

- [ ] 新建 `src/main/resources/db/migration/`；**不要改历史 `dianjian.sql`**。
- [ ] 命名约定：`V20261130_01__add_uk_voucher_order.sql`、`V20261130_02__add_uk_follow.sql`，为以后接 Flyway 留余地。

### 0.5 测试基线

- [ ] `mvn -q -DskipTests package` 通过。
- [ ] 现有 `DianJianApplicationTests` 是实验性测试（无断言），先保证能启动；后续替换为真正的集成测试。
- [ ] 修复第 0.4 节的消费者生命周期问题后，确认 `mvn test` 不会因为非 daemon 线程挂起。

---

## 4. 阶段 1：秒杀正确性（P0，2.5–3 天）

目标：**Redis 从零启动，链路自闭环**；500 并发库存 100 零超卖；同一用户 10 并发 1 单；DB 写失败不丢库存；key 丢失可恢复。

### 1.1 修复 Stream 消费链路（新 P0）

**现状问题**

- [VoucherOrderServiceImpl.java:92](src/main/java/com/dianjian/service/impl/VoucherOrderServiceImpl.java#L92)、[:121](src/main/java/com/dianjian/service/impl/VoucherOrderServiceImpl.java#L121) `XACK` 发到 `"s1"`，读的是 `stream.orders`；消息永远不确认。
- 全项目没有 `XGROUP CREATE`；新 Redis 上 `XREADGROUP` 报 `NOGROUP`。
- 外层 catch 调 `handlePendingList`，pending 里也报错，`while(true)` 空转。
- `@PostConstruct` 启动非 daemon 线程，无停止钩子。

**改动**

- [ ] `RedisConstants` 增加：

```java
public static final String STREAM_ORDERS_KEY = "stream.orders";
public static final String STREAM_ORDERS_GROUP = "g1";
public static final String STREAM_ORDERS_DLQ = "stream.orders.dlq";
public static final String STREAM_CONSUMER_PREFIX = "c1";
```

- [ ] `XACK` 全部改用 `STREAM_ORDERS_KEY`；不要在代码里再出现 `"s1"`。
- [ ] 消费者启动前创建消费组，幂等处理 `BUSYGROUP`：

```java
// 伪代码：必须用 MKSTREAM，否则 stream key 不存在时创建失败
redisTemplate.execute((RedisCallback<String>) conn ->
    conn.xGroupCreate(bytes(STREAM_ORDERS_KEY), STREAM_ORDERS_GROUP, ReadOffset.from("0"), true));
```

- [ ] 用 `SmartLifecycle`（或 `ApplicationRunner` + `@PreDestroy`）启停消费线程；线程池由 Spring 管理，支持 shutdown；不要让 `while(true)` 阻止 JVM 退出。
- [ ] 主循环异常时退避（如 500ms），不要忙等；遇到 `NOGROUP` 自动重建消费组。
- [ ] `handlePendingList` 增加最大重试次数（配置 `dianjian.seckill.max-retry`，默认 3）；超过后 `XADD` 到 `stream.orders.dlq` 并 `XACK`，同时 ERROR 告警。
- [ ] 消费者名改为 `c1-{hostname}-{pid}`，为多实例做准备。
- [ ] `seckill.lua` 的 `XADD` 加 `MAXLEN ~ 100000`，防止 Stream 无限增长。

**验收**

- [ ] `FLUSHALL` 后启动应用 → 秒杀 → 订单落库；`XPENDING stream.orders g1` 为 0。
- [ ] 处理中 kill 应用 → 重启 → pending 消息能补齐。
- [ ] 应用关闭时消费者线程能退出，`mvn test` 不挂起。

### 1.2 Lua 空库存保护（新 P0）

**现状**

[seckill.lua:17](src/main/resources/seckill.lua#L17)：

```lua
if(tonumber(redis.call('get', stockKey)) <= 0) then
```

key 不存在时 `GET` 返回 false，`tonumber(false)` 为 nil，`nil <= 0` 直接抛 Lua 错误。

**改动**

- [ ] 改为：

```lua
local stock = tonumber(redis.call('get', stockKey))
if stock == nil then
    return -1   -- 库存未初始化/活动未开始
end
if stock <= 0 then
    return 1    -- 库存不足
end
```

- [ ] Java 侧 `r == -1` 映射为业务失败（“活动未开始或库存未初始化”），打 ERROR 日志/告警，不再 500。

**验收**

- [ ] `DEL seckill:stock:{id}` 后请求返回业务错误，不产生订单，不是 500。
- [ ] 库存 0、重复用户、正常下单三个分支仍正确。

### 1.3 DB 唯一索引（checklist P0）

**改动**

- [ ] 新增 `V20261130_01__add_uk_voucher_order.sql`：

```sql
-- 执行前先查重，不要自动删历史订单
SELECT user_id, voucher_id, COUNT(*) AS cnt
FROM tb_voucher_order
GROUP BY user_id, voucher_id
HAVING cnt > 1;

ALTER TABLE tb_voucher_order
    ADD UNIQUE KEY uk_user_voucher (user_id, voucher_id);
```

- [ ] 如查重有数据，人工确认后再建索引；迁移脚本不要 `DELETE` 订单。
- [ ] 新增 `V20261130_02__add_uk_follow.sql`：

```sql
ALTER TABLE tb_follow
    ADD UNIQUE KEY uk_user_follow (user_id, follow_user_id);
```

- [ ] `README` 说明 migration 的执行顺序。

**验收**

- [ ] `SHOW INDEX FROM tb_voucher_order` 能看到 `uk_user_voucher`。
- [ ] 并发重复插入第二条失败；删除索引后能复现重复，证明索引生效。

### 1.4 订单创建事务边界（checklist P0）

**现状**

[VoucherOrderServiceImpl.java:147-188](src/main/java/com/dianjian/service/impl/VoucherOrderServiceImpl.java#L147-L188) 的 `createVoucherOrder` 是私有方法，由内部类直接调用，`@Transactional` 不会生效；扣库存和写订单不是一个事务。写订单失败时库存已经扣掉，消息重试会二次扣减。

**改动**

- [ ] 新建独立 Bean `SeckillOrderTxService`，提供：

```java
@Transactional(rollbackFor = Exception.class)
public SeckillOrderCreateResult create(VoucherOrder order) {
    // 1. 查重
    // 2. 条件扣库存：stock = stock - 1 WHERE stock > 0
    // 3. save(order)
    // 返回 SUCCESS / DUPLICATE / NO_STOCK
}
```

- [ ] 消费者在**事务外**获取 Redisson 锁（`tryLock(3, TimeUnit.SECONDS)`）；拿不到锁抛异常留给 pending 重试，**不能静默 ACK**。
- [ ] 消费者捕获 `DuplicateKeyException` → 视为幂等成功并 ACK；其他异常 → 不 ACK，重试。
- [ ] `NO_STOCK`：理论上是 Redis/DB 不一致。按 fail-closed 处理：Redis 库存置 0、ERROR 告警、ACK 该消息并进死信/人工核查；不要静默重试。
- [ ] 删除当前 active 路径里的私有 `createVoucherOrder` 逻辑；历史注释实现保留到 P2 单独清理提交。

**验收**

- [ ] 模拟 `save` 抛异常：事务回滚后 DB 库存不变，消息重试不会二次扣库存。
- [ ] 同一用户 10 并发：只有 1 个订单，返回结果稳定。
- [ ] 唯一索引冲突被当作幂等成功，不产生第二条订单。

### 1.5 Redis 库存 / 已购集合对账（checklist P0）

**现状**

库存只在 `addSeckillVoucher` 时写入 Redis；Redis 重启或 key 被淘汰后，Lua 里 `GET` 为空会报错；`seckill:order:{id}` 丢失后一人一单失效。

**改动**

- [ ] 新建 `SeckillReconcileService`，启动时 `ApplicationRunner` 执行：
  - 对 `end_time > now` 的秒杀券：库存 key 缺失 → `SETNX` DB 库存；
  - `seckill:order:{id}` 缺失 → 从 `tb_voucher_order` 分页查询，Pipeline 批量 `SADD` 重建；
  - key 存在但与 DB 不一致 → **只告警不覆盖**（Redis 可能已经扣了 pending 消息）。
- [ ] 定时任务（1–5 分钟）做同样的缺失修复 + 不一致告警：
  - 正常应满足 `redisStock <= dbStock`（差额是未落库消息）；
  - `redisStock > dbStock` 是危险信号（可能超卖），必须告警；
  - `redisStock < 0` 必须告警。
- [ ] [VoucherServiceImpl.java:56](src/main/java/com/dianjian/service/impl/VoucherServiceImpl.java#L56) 的 Redis 库存写入改到**事务提交后**执行（`@TransactionalEventListener(AFTER_COMMIT)` 或 `TransactionSynchronization`），避免回滚后留下脏 key。
- [ ] 对账逻辑要考虑“Redis 重启导致 Stream 消息丢失”的情况：库存按 DB 重建是正确的，但已返回 `orderId` 的用户可能没有订单；记录 ERROR + 告警，README 写清楚这个 at-most-once 取舍。

**验收**

- [ ] `DEL seckill:stock:{id}` → 重启/等待定时任务 → 库存恢复。
- [ ] `DEL seckill:order:{id}` → 已购用户集合从 DB 重建。
- [ ] 人为把 Redis 库存改成大于 DB 库存 → 告警日志出现。

### 1.6 测试与压测

- [ ] `SeckillLuaTest`：缺 key → -1；库存 0 → 1；重复用户 → 2；成功 → 0，库存 -1、Set 有用户、Stream 有消息。
- [ ] `SeckillOrderTxTest`：成功、重复、库存 0、模拟写失败回滚、唯一键冲突。
- [ ] `SeckillConcurrencyTest`：500 线程库存 100 → 100 订单、库存 0；同用户 10 并发 → 1 订单。
- [ ] `SeckillReconcileTest`：删 key 后恢复；删 Set 后重建。
- [ ] `jmeter/seckill.jmx`：500/1000 并发、同用户并发；token CSV 由 `scripts/gen-tokens.sh` 生成。
- [ ] `scripts/reset-seckill.sh`：重置库存/订单/Redis key，仅本地使用。
- [ ] 数字写入 `docs/MEASUREMENTS.md` 第 1 节。

### 1.7 P1 / P2 顺延

- P1：秒杀时间窗校验（begin/end 放 Redis，Lua 比较）；
- P1：重复请求返回原订单 ID，而不是只返回“不能重复下单”；
- P1：订单状态查询接口，解决异步下单“返回了 orderId 但订单还没落库”的体验；
- P1：多消费者 `XPENDING` + `XCLAIM`，处理实例宕机后的 pending 消息；
- P1：`RedisIdWorker` 用 `Instant.now()`，并确保 Redis AOF 持久化 ID 计数器；
- P2：清理 `VoucherOrderServiceImpl` 里注释掉的历史实现（单独提交，不与功能改动混合）。

---

## 5. 阶段 2：缓存（P0 + 紧邻 P1，2 天）

目标：不存在 ID 不落库；热点 key 逻辑过期瞬间只有一个回源；更新后缓存最终删除；命中率有数字。

### 2.1 布隆过滤器（checklist P0）

**改动**

- [ ] `pom.xml` 增加 Guava（Java 8 兼容，如 `30.1.1-jre` 或 `31.1-jre`）。
- [ ] 新建 `ShopBloomFilter`：
  - 启动时只查 `tb_shop.id`，加载到 `BloomFilter<Long>`；
  - `fpp = 0.01`，expectedInsertions 从配置读取；
  - 提供 `mightContain(Long id)`、`put(Long id)`；
  - 每 5 分钟重建一次（应对多实例/新数据），替换引用而不是清空原过滤器；
  - 加载失败时 fail-open（放行全部），避免把正常店铺全拦掉。
- [ ] `ShopServiceImpl.queryById` 先查 Bloom：明确不存在 → 直接返回 `Result.fail("店铺不存在")`，不查 Redis/DB。
- [ ] [ShopController.java:43-49](src/main/java/com/dianjian/controller/ShopController.java#L43-L49) 的 `saveShop` 改为调 `shopService.saveShop(shop)`；`IShopService` 新增方法；保存后 `bloomFilter.put(id)`。
- [ ] 空值缓存保留作为第二层，不能只靠 Bloom。

**验收**

- [ ] 随机 1 万个不存在 ID，DB 回源次数 ≈ 0（扣除 Bloom 误判）。
- [ ] 新增商铺后立即可查，不需要等过滤器重建。

### 2.2 热点商铺逻辑过期（checklist P0）

**现状**

[ShopServiceImpl.java:46-64](src/main/java/com/dianjian/service/impl/ShopServiceImpl.java#L46-L64) 当前只调用 `queryWithPassThrough`；逻辑过期代码在 [CacheClient.java:75-118](src/main/java/com/dianjian/utils/CacheClient.java#L75-L118)，但未启用，且 key 缺失时直接返回 null，会误报“店铺不存在”。

**改动**

- [ ] `CacheProperties` 增加 `dianjian.cache.hot-shop-ids`（列表，空 = 全部 pass-through）。
- [ ] `ShopServiceImpl.queryById` 按白名单路由：
  - 命中白名单 → `queryWithLogicalExpire`；
  - 其他 → `queryWithPassThrough`。
- [ ] 修 `queryWithLogicalExpire`：
  - `json == null` → 冷启动，加锁同步回源，用 `setWithLogicalExpire` 写入；DB 也没有 → 写 `""` 短 TTL；
  - `json == ""` → 空值缓存命中，直接返回 null；
  - 反序列化失败 → 删 key 当 miss 处理；
  - 热点 key 不设物理 TTL。
- [ ] 启动时预热白名单商铺（`ApplicationRunner`），避免首个请求冷启动。
- [ ] 缓存重建锁用 token + [unlock.lua](src/main/resources/unlock.lua) 比较删除；异步重建线程只能释放自己的锁，不能再用固定值 `"1"`。
- [ ] 重建线程池改为 Spring 管理（有界队列 + 拒绝策略 + shutdown），见 2.7。

**验收**

- [ ] 逻辑过期时间改成过去，100 并发 → 只有 1 次 DB 回源，其余返回旧值。
- [ ] 热点 key 手动删除后，首个请求能同步回源并写入逻辑过期结构，不再误报“店铺不存在”。

### 2.3 修复互斥锁路径（P0 缺陷）

**现状**

[CacheClient.java:141-164](src/main/java/com/dianjian/utils/CacheClient.java#L141-L164)：拿到锁失败后 `return queryWithMutex(...)`，递归返回时外层 `finally` 仍执行 `unlock(lockKey)`，删除别人的锁。

**改动**

- [ ] 只有 `tryLock` 成功才 `unlock`。
- [ ] 把递归改成有上限的重试（如 5 次 × 50ms）；超过后直接回源 DB，避免无限递归。
- [ ] 锁值用 UUID，复用 `unlock.lua` 比较删除。
- [ ] 如果最终只用逻辑过期、不再使用 `queryWithMutex`，也建议修掉或删除，不要留地雷。

**验收**

- [ ] 两个线程竞争同一 key，未拿到锁的线程不会删除对方的锁。
- [ ] 长时间竞争不会栈溢出。

### 2.4 更新一致性（P0 bugfix + P1 增强）

**现状**

[ShopServiceImpl.java:66-78](src/main/java/com/dianjian/service/impl/ShopServiceImpl.java#L66-L78) 在 `@Transactional` 方法内先更新 DB、再删缓存；删除发生在提交前，读请求可能把旧值重新写回。

**改动**

- [ ] **P0**：缓存删除放到事务提交后：
  - 发布 `ShopUpdatedEvent`；
  - `ShopCacheEvictListener` 用 `@TransactionalEventListener(phase = AFTER_COMMIT, fallbackExecution = true)` 删除缓存。
- [ ] **P1**：延迟 500ms 再删第二次，用 `TaskScheduler` 调度，不要在请求线程里 `sleep`。
- [ ] 检查 `updateById` 返回值；店铺不存在时返回失败，而不是 `ok`。
- [ ] `saveShop` 不需要删缓存，但要更新 Bloom。

**验收**

- [ ] 模拟“删缓存后、提交前”的并发读，旧值不会长期残留。
- [ ] 更新不存在的店铺返回失败。

### 2.5 随机 TTL（checklist P1，建议同批）

**改动**

- [ ] `CacheClient.set` 增加 0–300 秒抖动（配置 `dianjian.cache.ttl-jitter-seconds`）。
- [ ] 空值缓存不抖动，固定短 TTL。
- [ ] `setWithLogicalExpire` 不设物理 TTL，不受影响。

**验收**

- [ ] 采样 100 个商铺 key 的 TTL，过期时间分散。
- [ ] 批量导入商铺后不会在同一分钟集体失效。

### 2.6 缓存指标（checklist P1，但验收需要）

**改动**

- [ ] `pom.xml` 加 `spring-boot-starter-actuator`。
- [ ] `CacheClient` 注入 `MeterRegistry`，记录：
  - `cache.shop.requests{result=hit|miss|null}`
  - `cache.shop.db.load`
  - `cache.shop.rebuild`
- [ ] `application.yaml` 只暴露 `health,metrics`。
- [ ] 明确命中率口径，建议 `hit / (hit + miss + null)`，写入 MEASUREMENTS。
- [ ] 用 Redis `INFO stats` 前后差值做交叉验证。

**验收**

- [ ] `/actuator/metrics/cache.shop.requests` 能读到数据。
- [ ] MEASUREMENTS 有缓存命中率和 DB QPS 下降比例。

### 2.7 重建线程池（P2）

- [ ] 替换 `Executors.newFixedThreadPool(10)` 为 Spring 管理的有界线程池（队列上限 + 拒绝策略 + 监控）。
- [ ] 应用关闭时 shutdown，避免非 daemon 线程挂起测试。

### 2.8 测试与压测

- [ ] `CacheClientTest`：pass-through 命中/未命中/空值；逻辑过期新鲜/过期/冷启动；互斥锁所有权。
- [ ] `ShopCacheIntegrationTest`：Bloom 拦截不存在 ID；热点 key 100 并发单回源；更新后缓存删除；TTL 分散。
- [ ] `jmeter/shop-detail.jmx`：热点商铺 500 并发；不存在 ID 500 并发。
- [ ] 数字写入 `docs/MEASUREMENTS.md` 第 2 节。

---

## 6. 阶段 3：Feed（P0，1 天）

目标：收件箱 ≤ 1000；一次 10 条游标分页不重不漏；1 万粉丝推送不拖垮发布接口。

### 3.1 Key 命名与常量

- [ ] 代码当前是 `feed:{userId}`（[RedisConstants.java:19](src/main/java/com/dianjian/utils/RedisConstants.java#L19)），spec 写 `feed:inbox:{userId}`。**建议保留代码现状，改 spec 一处**，避免无意义迁移；如果要统一成 `feed:inbox:`，就同时改 `RedisConstants`、`CLAUDE.md` key 表和 spec。
- [ ] 新增常量：

```java
public static final int FEED_MAX_SIZE = 1000;
public static final int FEED_PAGE_SIZE = 10;
public static final int FEED_PUSH_BATCH = 500;
```

### 3.2 修复分页条数（checklist P0）

**现状**

[BlogServiceImpl.java:176](src/main/java/com/dianjian/service/impl/BlogServiceImpl.java#L176) 固定 `count=2`。

**改动**

- [ ] 改为 `SystemConstants.MAX_PAGE_SIZE`（10）或 `dianjian.feed.page-size`。
- [ ] `offset` 为空/负数时按 0 处理。
- [ ] 空结果返回空 `ScrollResult`（`list=[]`），不要返回 `Result.ok()` 让前端拿到 `data=null`。
- [ ] 保持 `/blog/of/follow?lastId=&offset=` 的 API 和返回结构不变。

**验收**

- [ ] 一次返回 10 条；游标能继续翻页。

### 3.3 收件箱裁剪（checklist P0）

**现状**

[BlogServiceImpl.java:158-164](src/main/java/com/dianjian/service/impl/BlogServiceImpl.java#L158-L164) 在请求线程里逐个 `ZADD`，没有裁剪。

**改动**

- [ ] 整个推送循环只取**一个时间戳**，避免同一篇笔记在不同粉丝里 score 不同。
- [ ] 每个粉丝 `ZADD` 后执行 `ZREMRANGEBYRANK key 0 -1001`（保留最新 1000 条）。
- [ ] 用 `executePipelined` 分批（如 500 个粉丝一批），不要 1 万次同步往返。
- [ ] 粉丝查询只 `select("user_id")`，不要查整行。
- [ ] 保持同步扇出作为 P0；异步扇出放 P1。

**验收**

- [ ] 连续推送 1500 条，`ZCARD feed:{userId}` 保持 1000，最旧的被删。
- [ ] 1 万粉丝推送耗时可控，发布接口不被拖垮（记录到 MEASUREMENTS）。

### 3.4 同时间戳游标语义（checklist P1，但必须测）

- [ ] 构造 25 条同一毫秒的 blog，每页 10 条，验证 10/10/5、不重不漏。
- [ ] 当前 [BlogServiceImpl.java:190-195](src/main/java/com/dianjian/service/impl/BlogServiceImpl.java#L190-L195) 的 `minTime + offset` 逻辑本身是标准做法；测试暴露边界问题再修，不要先改算法。
- [ ] 在 README 或注释里写清楚“同一 Score 的偏移”规则。

### 3.5 P1 顺延

- P1：异步扇出：有界线程池 + 失败重试/告警，发布接口只等 DB 保存；
- P1：`tb_follow` 唯一索引 + `FollowServiceImpl.follow` 幂等（重复关注会产生重复扇出）；
- P1：Feed 推送失败补偿、冷用户收件箱清理；
- P2：`isBlogLiked` 的 N+1 Redis 查询改 Pipeline。

---

## 7. 阶段 4：横切 P0 收口（1 天）

### 4.1 logout（checklist P0）

- [ ] `UserController.logout` 读取 `authorization` 头（`@RequestHeader(value = "authorization", required = false)`）。
- [ ] `IUserService` / `UserServiceImpl` 增加 `logout(String token)`：删除 `login:token:{token}`。
- [ ] 清理 `UserHolder`。
- [ ] 返回成功；token 为空也返回成功（幂等）。

**验收**

- [ ] 登录 → logout → 原 token 请求受保护接口返回 401。
- [ ] 重复 logout 不报错。

### 4.2 README（checklist P0）

- [ ] 架构图/模块说明；
- [ ] 启动步骤：MySQL、Redis、`mvn spring-boot:run`；
- [ ] API 列表（标注需要登录的接口）；
- [ ] Redis key 表（与 `CLAUDE.md` 第 5 节一致）；
- [ ] migration 执行方式；
- [ ] 压测结果链接到 `docs/MEASUREMENTS.md`；
- [ ] 已知限制：Redis Stream at-most-once、Bloom 多实例、热点白名单手工配置。

### 4.3 JMeter 与 MEASUREMENTS（checklist P0）

- [ ] `jmeter/seckill.jmx`、`jmeter/shop-detail.jmx`；`jmeter/feed.jmx`（P1，做异步扇出时补）；
- [ ] `scripts/gen-tokens.sh` 生成 token CSV；
- [ ] `scripts/reset-seckill.sh` 重置本地数据；
- [ ] `docs/MEASUREMENTS.md` 填完：
  - 环境（CPU/内存/Docker/JMeter/Redis/MySQL 版本）；
  - 秒杀 500/1000 并发、同用户并发；
  - 商铺详情、不存在 ID、热点过期；
  - Feed 100/10000 粉丝；
  - 每个数字对应一次测试/压测。
- [ ] 简历里的每个数字都能在 MEASUREMENTS 找到出处；没有测过的留空。

### 4.4 Checklist 与文档收口

- [ ] `docs/PROJECT_1_GAP_CHECKLIST.md` 勾选 P0，补“证据/指标”列（文件、测试类、JMeter 结果、MEASUREMENTS 行号）。
- [ ] `CLAUDE.md` Redis key 表同步新增 key（如果新增）。
- [ ] `mvn test` 通过；`mvn -q -DskipTests package` 通过。
- [ ] 没有硬编码密码；没有提交 `target/`、`.idea/`、日志、JMeter 结果、真实密钥。

---

## 8. 测试与压测计划

### 8.1 测试分层

| 层级 | 工具 | 覆盖 |
|---|---|---|
| 单元测试 | JUnit 5 + Mockito | 事务返回值、分页游标计算、结果映射 |
| 集成测试 | Testcontainers（MySQL + Redis）或本地 compose | Lua、Stream、唯一索引、事务回滚、Bloom、逻辑过期、Feed 裁剪 |
| HTTP 压测 | JMeter | 秒杀、商铺详情、Feed 首页 |
| 数据校验 | SQL + Redis CLI | 最终库存、订单数、重复订单、ZCARD、pending |

### 8.2 Testcontainers 约定

- 优先用 Testcontainers；如果 CI/本机 Docker 不可用，提供 `scripts/test-local.sh` 启动 compose 后跑同一组测试。
- Redis 容器必须与生产一致开启 AOF（测试 Stream 恢复时）。
- MySQL 容器初始化：`dianjian.sql` + migration 按顺序执行。

### 8.3 JMeter 场景

| 脚本 | 场景 | 关键断言 |
|---|---|---|
| `seckill.jmx` | 500 并发、库存 100 | 订单 100、库存 0、无重复订单 |
| `seckill.jmx` | 1000 并发、库存 100 | 同上，记录 P99 |
| `seckill.jmx` | 同一用户 10 并发 | 订单 1 |
| `shop-detail.jmx` | 热点商铺 500 并发 | 命中率、P99 |
| `shop-detail.jmx` | 随机不存在 ID 500 并发 | DB 查询接近 0 |
| `feed.jmx` | 100 / 10000 粉丝发布 | 推送耗时、收件箱 size |

### 8.4 测量记录

`docs/MEASUREMENTS.md` 已有模板；补充：

- 测试日期、commit hash、机器配置；
- JMeter 版本、线程数、Ramp-up、持续时间；
- 数据准备方式（库存、用户数、粉丝数）；
- 每次测试后的 SQL/Redis 校验命令。

---

## 9. 验收矩阵

| 模块 | 验收项 | 证据 |
|---|---|---|
| 秒杀 | 新 Redis `FLUSHALL` 后链路自闭环 | 集成测试 + `XPENDING=0` |
| 秒杀 | 500 并发 / 库存 100 → 0 超卖、100 订单 | JMeter + SQL |
| 秒杀 | 同一用户 10 并发 → 1 单 | 集成测试 |
| 秒杀 | 模拟写订单失败 → 库存不丢 | 集成测试 |
| 秒杀 | 删库存 key → 重启/定时任务恢复 | 集成测试 |
| 秒杀 | 重复消息不产生第二条订单 | 唯一索引 + 集成测试 |
| 缓存 | 随机不存在 ID → DB 回源 ≈ 0 | 指标 + 测试 |
| 缓存 | 热点 key 过期 100 并发 → 1 回源 | 指标 + 测试 |
| 缓存 | 更新后缓存最终删除 | 并发读写测试 |
| 缓存 | 命中率、DB QPS 下降有数字 | MEASUREMENTS |
| Feed | 1500 次推送后 `ZCARD=1000` | 测试 |
| Feed | 同时间戳分页不重不漏 | 测试 |
| Feed | 1 万粉丝推送耗时可控 | 测试 + MEASUREMENTS |
| 登录 | logout 后原 token 401 | 集成测试 |
| 运维 | README + JMeter + 无密钥 | 人工检查 |

---

## 10. 风险与取舍

1. **Redis Stream 是 at-most-once**：Redis 丢数据时，库存可以按 DB 重建，但已返回 `orderId`、消息却丢失的用户会没有订单。用 AOF `everysec` + 告警 + P1 的订单状态查询兜底；不要声称“绝不丢单”。
2. **Guava BloomFilter 是单实例内存态**：多实例下新商铺可能短暂误判；用 5 分钟重建 + 本地新增 `put` 缓解。如果要求多实例强一致，改用 Redisson `RBloomFilter`，但与 spec 的“Guava”表述不一致，需要同步文档。
3. **唯一索引 migration 可能因历史重复数据失败**：先查重、人工处理，不要自动删订单。
4. **热点白名单是手工配置**：这是 checklist 允许的“先配置/白名单，避免过度设计”，但要在 README 写清楚。
5. **没有 Flyway**：migration 靠 README/部署脚本执行；后续要自动化再加 Flyway，不在本次 P0 范围。
6. **spec 标题写“多级缓存”，但验收只到 Redis 层**：本次不做本地 Caffeine，避免为了文案加组件。
7. **异步下单 UX**：接口返回 `orderId` 时订单可能还没落库；P0 先接受，P1 加订单状态查询接口。`NO_STOCK` 属于异常路径，按 fail-closed 处理并告警。
8. **消费者生命周期**：`@PostConstruct` 启动线程是反模式；改为 Spring 管理后，测试和关停才可控。

---

## 11. 待确认决策

| # | 决策 | 建议默认值 | 影响 |
|---|---|---|---|
| 1 | Feed key 命名 | 保留 `feed:{userId}`，改 spec 一处 | 改动最小；若选 `feed:inbox:` 则改代码 + 两处文档 |
| 2 | Bloom 实现 | Guava + 5 分钟重建 | 符合 spec；多实例有短暂误判 |
| 3 | P1 是否同批 | 随机 TTL、延迟双删、缓存指标与缓存 P0 同批 | 三项都很小，且验收“雪崩/一致性/命中率”需要 |
| 4 | 测试环境 | Docker + Testcontainers | 本机已装 Docker；CI 不可用时用 compose 脚本 |
| 5 | 是否保留 `queryWithMutex` | 修复并保留，作为逻辑过期的备用方案 | 不留地雷；删除也可以，但要在文档说明 |

---

## 12. 提交计划

> 一次只做一个模块；每个提交可独立编译、可回滚。不要把所有改动混在一个 commit。
>
> **2026-12-04 进度**：阶段 0、1.1、1.2、1.3、1.4、1.5 已完成；1.1 `d4c014c`、1.2 `462dbb9`、1.3 `d23f4a4`、1.4 `924de6f`，1.5 已完成；分支 `feature/seckill-p0`；以下保留原始提交计划，未完成项按新顺序继续。

| # | 提交信息（建议） | 内容 |
|---|---|---|
| 1 | `chore(config): externalize datasource/redis/upload config` | 阶段 0.2 |
| 2 | `chore(docker): add local mysql/redis compose` | 阶段 0.3 |
| 3 | `chore(db): add migration directory` | 阶段 0.4 |
| 4 | `fix(seckill): repair stream group/ack/pending lifecycle` | 阶段 1.1 |
| 5 | `fix(seckill): guard missing stock key in lua` | 阶段 1.2 |
| 6 | `feat(db): add unique index uk_user_voucher` | 阶段 1.3 |
| 7 | `refactor(seckill): extract transactional order creation` | 阶段 1.4 |
| 8 | `feat(seckill): reconcile redis stock and order set` | 阶段 1.5 |
| 9 | `test(seckill): add concurrency and recovery tests` | 阶段 1.6 |
| 10 | `perf(seckill): add jmeter script and measurements` | 阶段 1.6 |
| 11 | `feat(cache): add guava bloom filter` | 阶段 2.1 |
| 12 | `feat(cache): enable logical expire for hot shops` | 阶段 2.2 |
| 13 | `fix(cache): fix mutex lock ownership and null-cache semantics` | 阶段 2.3 |
| 14 | `fix(cache): evict cache after commit + delayed double delete` | 阶段 2.4 |
| 15 | `feat(cache): add ttl jitter and cache metrics` | 阶段 2.5 / 2.6 |
| 16 | `test(cache): add cache integration tests` | 阶段 2.8 |
| 17 | `fix(feed): fix page size and trim inbox` | 阶段 3.2 / 3.3 |
| 18 | `test(feed): add pagination and trim tests` | 阶段 3.4 |
| 19 | `feat(auth): implement logout` | 阶段 4.1 |
| 20 | `docs: add README and fill measurements` | 阶段 4.2 / 4.3 |
| 21 | `chore: update gap checklist with evidence` | 阶段 4.4 |

提交信息结尾按当前提交约定加：

```
Co-Authored-By: Claude Code <noreply@anthropic.com>
```

> 如果用户后续要求不加，以用户要求为准。

---

## 13. 完成定义（DoD）

- [ ] `docs/PROJECT_1_GAP_CHECKLIST.md` 中 P0 项全部完成，且有证据。
- [ ] 秒杀：500 并发库存 100 零超卖；同用户 10 并发 1 单；重复请求无第二条订单。
- [ ] 秒杀：Redis 重启/key 丢失后可恢复或明确告警。
- [ ] 缓存：穿透 DB 回源≈0；击穿单回源；雪崩 TTL 分散；更新后缓存最终删除。
- [ ] Feed：收件箱 ≤1000；分页不重不漏；1 万粉丝推送有耗时数据。
- [ ] `mvn test` 通过；关键并发场景有测试/压测证据。
- [ ] README 写清楚架构、启动、API、Redis key、migration、压测结果。
- [ ] `docs/MEASUREMENTS.md` 每个数字都能对应到一次测试/压测。
- [ ] 没有硬编码密码、没有提交生成物、没有真实密钥。

---

## 14. 开工顺序

1. 先做阶段 0（配置外置 + compose + migration 目录），保证本地能跑。
2. 阶段 1.1 已完成；接下来做 1.2（Lua 保护）和 1.3（唯一索引），再用集成测试证明“新 Redis 能下单”。
3. 做 1.3（唯一索引）和 1.4（事务），再跑并发测试；确认零超卖、零重复。
4. 做 1.5（对账），做恢复测试；然后跑 JMeter，写 MEASUREMENTS。
5. 秒杀收口后再进缓存；缓存收口后再进 Feed；最后做横切 P0。
6. 每个阶段结束：`mvn -q -DskipTests package` + 对应测试 + 更新 checklist；不通过不进入下一阶段。

---

## 15. 下一步计划（2026-11-30 更新）

> 目标：国内大厂 + 大型外企，AI 应用 / Agent / 后端方向。
>
> 原则：先把 Java 交易项目做到“可写简历”，再做一个独立的薄 Agent 项目；**不要把 Agent 塞进本仓库**。

### 15.1 当前进度

| 项 | 状态 |
|---|---|
| 阶段 0：配置外置、Docker Compose、README、质量门 | ✅ 已完成 |
| 1.1 Stream 消费链路：ACK / 消费组 / 生命周期 / pending | ✅ 已完成，commit `d4c014c`，分支 `feature/seckill-p0` |
| 1.2 Lua 空库存保护 | ✅ 已完成（2026-11-30） |
| 1.3 DB 唯一索引 `uk_user_voucher` | ✅ 已完成（2026-11-30） |
| 1.4 事务边界 + 锁失败处理 | ✅ 已完成（2026-11-30） |
| 1.5 库存 / 已购 Set 对账 | ✅ 已完成（2026-12-04） |
| 1.6 集成测试 + JMeter | ✅ 已完成（2026-12-04） |
| 2.x 缓存 | ✅ 2.1 Bloom、2.2 逻辑过期、2.4 延迟双删、2.5 随机 TTL、2.6 命中率指标、2.8 集成测试已完成 |
| 3.x Feed | ✅ 3.1–3.4 + 大 V 异步扇出已完成 |
| 4.x 横切 P0 | ✅ logout、配置外置、README、JMeter 已完成；P1 待做 |
| 5.x 关注幂等 | ✅ `uk_user_follow` + 先查后插 + DuplicateKey 幂等已完成 |
| Agent-facing API | ⬜ 新增 |
| 独立 Agent 项目 | ⬜ 新仓库 |

### 15.2 Java 项目剩余 P0（约 8–9 天）

1. 1.2 Lua 空库存保护（0.5 天，已完成）
2. 1.3 `uk_user_voucher` migration（0.5 天，已完成）
3. 1.4 事务 + 锁失败处理（1 天，已完成）
4. 1.5 对账（1 天，已完成）
5. 1.6 集成测试 + JMeter（1.5–2 天，已完成）
6. 缓存 2.1–2.6 + 2.8 集成测试（2 天，已完成）
7. Feed 3.1–3.4 + 异步扇出（1 天，已完成）
8. 横切 4.1–4.4（1 天，已完成）

验收：

- 500 并发库存 100：零超卖、订单 100；
- 同一用户 10 并发：1 单；
- 模拟 DB 写失败：库存不丢；
- 删库存 key：恢复或明确告警；
- 缓存命中率、DB QPS 下降有数字；
- Feed 1500 条后 `ZCARD=1000`，分页不重不漏；
- `mvn test` 通过，关键场景有集成测试；
- 每个数字都在 `docs/MEASUREMENTS.md` 有出处。

### 15.3 Agent-facing API（在本仓库做，约 1–2 天）

Java 项目只提供“权威动作接口”，不写 LLM/Agent 逻辑：

| 接口/能力 | 作用 |
|---|---|
| `GET /voucher-order/{orderId}` | 订单状态查询 |
| `POST /voucher-order/seckill/{id}` + `Idempotency-Key` | 幂等秒杀 |
| `POST /voucher-order/{id}/cancel` + `confirmationToken` | 用户确认后取消 |
| 审计日志 | 谁、何时、对哪个订单做了什么 |
| 服务间鉴权 | Agent 不能裸调管理接口 |
| OpenAPI / Knife4j | 给 Agent 项目生成工具定义 |

契约参考：`D:\Code\portfolio-docs\agent-api-contract.md`。

### 15.4 独立 Agent 项目（新仓库，约 1–2 周）

**不要把 Agent 合并进本仓库。** 推荐 Python + FastAPI / LangGraph。

工具集：

1. `query_order` → 本项目；
2. `cancel_order` → 本项目（写操作，必须用户确认）；
3. `query_policy` → 项目二 RAG（只读）；
4. `query_voucher_stock` → 本项目。

必须有的 Agent 能力：

- 写操作前向用户确认；
- 工具调用带幂等键；
- 每次工具调用记录 trace / audit；
- 小型评测集：该调工具 / 不该调工具 / 缺参数 / 用户拒绝确认；
- 端到端 demo：用户说“帮我把订单 X 退了” → 查政策 → 请求确认 → 调 Java 取消接口 → 返回结果。

### 15.5 三周节奏

| 周 | 内容 |
|---|---|
| 第 1 周 | 1.2–1.5 + 秒杀集成测试 |
| 第 2 周 | 缓存 + Feed + JMeter + MEASUREMENTS |
| 第 3 周 | Agent-facing API；开始独立 Agent 项目（约 1–2 周）；准备简历 / 面试话术 |

### 15.6 简历可写门槛

- P0 全部完成，无已知 correctness bug；
- `mvn test` 通过，关键并发场景有集成测试；
- JMeter 数字：零超卖、一人一单、缓存命中率、Feed 裁剪；
- README + MEASUREMENTS，每个数字有出处；
- 能逐行解释 Lua / Stream / Redisson / 缓存 / Feed，并讲清取舍；
- 有一个差异化点：Agent 幂等 / 审计，或可观测性 / CI；
- 不要写：Spring Session、UV 接口、评论功能、多级缓存、无数据的零超卖/QPS/P99、独立从零设计。

### 15.7 不做

- 不把 Agent 塞进 Java 仓库；
- 不引入 Kafka / RocketMQ；
- 不引入 Spring Cloud / 微服务；
- 不引入 Spring Session / 本地多级缓存；
- 不为了简历加评论 / UV 等空功能；
- 不在没有压测数据时写 QPS / P99 / 命中率；
- 不在这个项目上无限加功能，RAG / Agent 项目才是 AI 岗位的主叙事。
