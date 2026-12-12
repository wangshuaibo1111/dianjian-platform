# 项目一 Gap Checklist（dianjian → 简历项目一）

> 目标：把当前店见代码改造成 `D:\Code\portfolio-docs\project-1-spec.md` 描述的同城探店平台。
> 规则：一次只做一个模块；每项完成后写“证据 / 指标”，不要只打勾。
> 当前基线：2026-11-30，`master` 分支。

## 0. 现状速览

| 模块 | 当前状态 | 结论 |
|---|---|---|
| 秒杀 | Lua + Redis Stream + Redisson + DB 库存判断 | 主链路已通；缺 DB 唯一索引、事务边界、库存对账、压测 |
| 缓存 | Cache Aside + 空值缓存 + BloomFilter + 热点逻辑过期 + 延迟双删 + 随机 TTL + Micrometer 指标 | — |
| Feed | ZSet 推模式 + 游标分页 + 裁剪 1000 + Pipeline + 异步扇出 | 推送失败重试、冷收件箱清理（P1/P2） |
| 登录 | Token + Redis Hash + 自动续期 + logout | 与简历“Spring Session”表述不一致 |
| 点赞/关注 | ZSet Top5 + Set SINTER + 关注唯一索引/幂等 | 已实现 |
| 运维 | 无 | README、Docker、Nginx、JMeter、集成测试全部待补 |

---

## 1. 秒杀系统（P0）

### 1.1 已实现

- [x] Redis Lua 原子校验库存 + 一人一单 + 扣减 + `XADD stream.orders`
  - 证据：`src/main/resources/seckill.lua`
- [x] Redis Stream 异步消费 + pending-list 处理
  - 证据：`SeckillStreamConsumer`（2026-11-30 重构）
- [x] 2026-11-30 修复 Stream 消费链路：ACK key（`s1` → `stream.orders`）、`XGROUP CREATE ... MKSTREAM`、`SmartLifecycle` 启停、pending 重试/死信、稳定 ASCII consumer 名
  - 验证：下单后 `XPENDING=0`；停应用后 XADD，重启能消费；手动挂起 pending，重启能补齐；重复消息不产生第二条订单
- [x] Redisson 每用户锁（`lock:order:{userId}`）
  - 证据：`VoucherOrderServiceImpl.createVoucherOrder`
- [x] DB 条件扣库存（`stock = stock - 1 WHERE stock > 0`）
  - 证据：`VoucherOrderServiceImpl.createVoucherOrder`
- [x] 新增秒杀券时初始化 Redis 库存
  - 证据：`VoucherServiceImpl.addSeckillVoucher`

### 1.2 待补（按优先级）

- [x] **2026-11-30：修复 Lua 库存 key 缺失导致 500**
  - 做法：`tonumber(GET stockKey)` 为 nil 时返回 -1，Java 映射为“活动未开始或库存未初始化”
  - 验证：`DEL seckill:stock:{id}` 后请求返回 HTTP 200 + 业务失败，不产生订单
- [x] **P0：DB 唯一索引 `uk_user_voucher(user_id, voucher_id)`**
  - 现状：`src/main/resources/db/dianjian.sql` 的 `tb_voucher_order` 只有主键。
  - 做法：新增 migration SQL（不要直接改历史 SQL 文件），在部署脚本中执行。
  - 验收：`SHOW INDEX FROM tb_voucher_order` 能看到唯一索引；并发重复下单插入失败。
  - 证据：`src/main/resources/db/migration/V20261130_01__add_uk_voucher_order.sql`；本地 `SHOW INDEX` 可见；重复插入报 `ERROR 1062`。
- [x] **P0：订单创建事务边界**
  - 现状：`createVoucherOrder` 是私有方法，且当前活跃代码没有生效的 `@Transactional`；扣库存与写订单不是一个事务。
  - 做法：抽到独立 Bean 的 public 方法，或使用 `TransactionTemplate`；失败时库存回补/消息重试。
  - 验收：模拟写订单失败，库存不丢；订单与库存最终一致。
  - 证据：`SeckillOrderTxService#create` 独立 Bean `@Transactional`；模拟 `user_id` 为空写订单失败后 DB 库存不变；`NO_STOCK` 时 Redis 库存置 0 并进死信。
- [x] **P0：Redis 库存对账 / 重建**
  - 现状：库存只在新增券时写入 Redis；Redis 重启或 key 被淘汰后，Lua 里 `GET` 为空会报错。
  - 做法：启动时从 DB 对账，或定时任务 + 管理端重建接口。
  - 验收：清空 `seckill:stock:{id}` 后重启/触发对账，库存恢复。
  - 证据：`SeckillReconcileService`（`ApplicationRunner` + `@Scheduled` 60s）；删库存 key / 已购 Set 后重启或等待自动恢复；`redisStock > dbStock` 告警且不覆盖。
- [ ] **P1：订单状态与幂等**
  - 现状：`tb_voucher_order.status` 存在，但没有取消/超时未支付流程。
  - 做法：至少明确“重复请求返回同一订单”或“明确失败”；不要静默重复扣库存。
  - 验收：同一用户同一券并发 10 次，只有 1 个订单，返回结果稳定。
- [x] **2026-12-04 秒杀集成测试**
  - `SeckillConcurrencyTest`：500 并发库存 100 → 100 订单；同用户 10 并发 → 1 订单；对账恢复。
  - 证据：`docs/MEASUREMENTS.md` 第 1 节 JUnit 记录。
- [x] **P1：JMeter 压测**
  - 场景：库存 100，500/1000 并发；同一用户并发；Redis 重启恢复。
  - 记录：QPS、P50/P99、错误率、最终库存、订单数、重复订单数。
  - 输出：`docs/MEASUREMENTS.md` + `.jmx` 文件 + 结果截图/CSV。
  - 证据：2026-12-04 JMeter 5.6.3：500 并发 247.4 QPS / P99 1085ms；1000 并发 298.2 QPS / P99 2183ms；均 100 订单、库存 0、重复 0、HTTP 错误 0%。
- [ ] **P2：清理注释掉的旧实现**
  - `VoucherOrderServiceImpl` 里保留多段历史实现（阻塞队列、简单锁、synchronized），影响阅读。
  - 单独提交清理，不要和功能改动混在一起。

### 1.3 验收标准

- 500 并发、库存 100：最终库存 0，订单 100，无超卖。
- 同一用户并发 10 次：只有 1 个订单。
- 重复请求不会产生第二条订单（Redis Set + DB 唯一索引双保险）。
- Redis 重启后库存能恢复或明确告警。
- 压测数字写入 `docs/MEASUREMENTS.md`。

---

## 2. 缓存架构（P0/P1）

### 2.1 已实现

- [x] Cache Aside：更新 DB 后删除缓存
  - 证据：`ShopServiceImpl.update`
- [x] 空值缓存防穿透
  - 证据：`CacheClient.queryWithPassThrough`
- [x] 互斥锁重建缓存（代码已有）
  - 证据：`CacheClient.queryWithMutex`
- [x] 逻辑过期重建（2026-12-04 已启用热点白名单）
  - 证据：`CacheClient.queryWithLogicalExpire`

### 2.2 待补

- [x] **P0：启用逻辑过期处理热点商铺**
  - 现状：`ShopServiceImpl.queryById` 当前只调用 `queryWithPassThrough`。
  - 做法：热点店铺走 `queryWithLogicalExpire`，普通店铺走 pass-through；热点判定可以先用配置/白名单，避免过度设计。
  - 验收：热点 key 逻辑过期瞬间 100 并发，只有一个线程回源重建。
  - 证据：`dianjian.cache.hot-shop-ids=2` + 2s 逻辑 TTL；Redis TTL=-1；过期后 `expireTime` 刷新；`DEL` 后冷启动恢复；非热点商铺 TTL=1799。
- [x] **2026-12-04 修复 `queryWithMutex` 锁所有权**：UUID token + `unlock.lua` 比较删除 + 有界重试，未拿到锁不再误删。
- [x] **P0：布隆过滤器防穿透**
  - 做法：启动时加载 `tb_shop.id` 到 Guava BloomFilter；不存在 ID 直接返回；空值缓存保留作为第二层。
  - 注意：BloomFilter 有误判率，不能替代空值缓存；新增商铺要更新过滤器。
  - 验收：随机不存在 ID 压测，DB 查询次数接近 0。
  - 证据：`ShopBloomFilter` 启动加载 + 5 分钟重建 + 新增 `put`；8 个不存在 ID 全部被 Bloom 拦截，DB 回源 0；新增商铺可正常查询。
- [x] **P1：随机 TTL 防雪崩**
  - 做法：`CACHE_SHOP_TTL + random(0, 5min)`；不同 key 的过期时间打散。
  - 验收：批量导入商铺后，缓存过期时间不集中。
  - 证据：5 个商铺 TTL 分别为 2093/1915/1999/1939/1909 秒，均在 1800–2100 之间且分散。
- [x] **P1：延迟双删**
  - 做法：更新 DB → 删缓存 → 延迟 500ms 再删一次；或使用消息/订阅（不要求）。
  - 验收：并发读写测试中，旧值不会长期残留。
  - 证据：`ShopServiceImpl.update` 发布 `ShopUpdatedEvent`；`ShopCacheEvictListener` 在 `AFTER_COMMIT` 删一次，再用 `TaskScheduler` 延迟（默认 500ms，测试 5s）删第二次；手动 stale 缓存被清掉。
- [x] **P1：缓存命中率指标**
  - 做法：Micrometer Counter 或 Redis `INFO stats` 前后差值；至少记录 `keyspace_hits / (hits+misses)`。
  - 验收：压测报告中有命中率，而不是“感觉缓存有效”。
  - 证据：`CacheMetrics` 记录 `cache.shop.hit/miss/null/db.load/stale/rebuild`；`/actuator/metrics/cache.shop.*` 可读；功能验证 hit=1、miss=3、null=1、db.load=3。
- [x] **2026-12-04 缓存集成测试**
  - `ShopCacheIntegrationTest` 5 个用例：pass-through 命中、空值缓存、Bloom 拦截、逻辑过期后台重建、afterCommit + 延迟删除。
  - 结果：Tests run: 5, Failures: 0, Errors: 0。
- [ ] **P2：重建线程池隔离**
  - 现状：`CacheClient` 用固定 10 线程池；缓存重建和业务线程隔离，但队列无界。
  - 做法：有界队列 + 拒绝策略 + 监控。

### 2.3 验收标准

- 穿透：不存在 ID 的请求不落到 DB（或只有极少量）。
- 击穿：热点 key 过期时只有一个回源线程。
- 雪崩：批量 key 过期时间分散。
- 一致性：更新商铺后，缓存最终删除。
- 压测报告包含缓存命中率、DB QPS 下降比例。

---

## 3. Feed 流（P0/P1）

### 3.1 已实现

- [x] 推模式：发布笔记时写入粉丝 `feed:{userId}` ZSet
  - 证据：`BlogServiceImpl.saveBlog`
- [x] 游标分页：按时间戳 + offset 读取
  - 证据：`BlogServiceImpl.queryBlogOfFollow`

### 3.2 待补

- [x] **P0：收件箱裁剪到 1000**
  - 做法：`ZADD` 后执行 `ZREMRANGEBYRANK feed:{userId} 0 -1001`。
  - 验收：连续推送 1500 条，ZSet size 保持 1000。
  - 证据：`FeedService` Pipeline 500/批；`FeedIntegrationTest` 1500 条后 size=1000，最旧 500 条被裁掉。
- [x] **P0：修复分页条数**
  - 现状：`queryBlogOfFollow` 里 `reverseRangeByScoreWithScores(key, 0, max, offset, 2)` 固定取 2 条。
  - 做法：改为 `SystemConstants.MAX_PAGE_SIZE` 或配置项。
  - 验收：一次返回 10 条（或配置值），游标能继续翻页。
  - 证据：改为 10 条/页；`FeedIntegrationTest` 25 条同毫秒分页 10/10/5。
- [x] **P1：重复时间戳的游标语义**
  - 现状：同一毫秒发布多条时，offset 计算容易漏/重。
  - 做法：补测试，明确“同一 Score 的偏移”规则。
  - 证据：测试发现整页同分时 offset 未累加，第三页重复第二页；已修复为 `minTime == max` 时 `offset += 本页同分条数`。
- [x] **P1：大 V 粉丝推送优化**
  - 现状：请求线程里 for 循环逐个 `ZADD`。
  - 做法：Redis Pipeline 批量写；粉丝很多时改异步任务。
  - 验收：1 万粉丝推送耗时可控，不阻塞发布接口。
  - 证据：`FeedService` 有界线程池 + CallerRunsPolicy；Pipeline 500/批；`FeedLoadTest` 1 万粉丝发布 API 19ms、后台推送 1525ms。
- [ ] **P2：冷用户收件箱清理**
  - 可选：长期不登录用户清理 feed，控制内存。

### 3.3 验收标准

- 收件箱最多 1000 条。
- 分页不重不漏（含同一时间戳多条）。
- 1 万粉丝推送不会把发布接口拖垮。

---

## 4. 登录态（P0/P1）

### 4.1 已实现

- [x] 验证码：`login:code:{phone}`，2 分钟
- [x] 登录：随机 Token + Redis Hash `login:token:{token}`
- [x] 刷新：`RefreshTokenInterceptor` 每次请求续期
- [x] 拦截：`LoginInterceptor` 未登录返回 401
- [x] 登出：删除 `login:token:{token}` + 清 `UserHolder`（2026-12-04）
  - 证据：`LogoutTest` 验证登出后旧 Token 请求 `/user/me` 返回 401

### 4.2 待补

- [x] **P0：实现 logout**
  - 现状：`UserController.logout` 是 TODO，返回“功能未完成”。
  - 做法：删除 `login:token:{token}`，清理 `UserHolder`；返回成功。
  - 验收：登出后原 Token 再请求受保护接口返回 401。
  - 证据：`LogoutTest` 通过（Tests run: 1, Failures: 0）；Token 删除后 `/user/me` 返回 401。
- [ ] **P1：简历表述对齐**
  - 现状：代码是“Token + Redis Hash”，简历写的是“Spring Session + Redis Hash”。
  - 建议：改简历表述为“Redis 分布式登录态（Token + Hash + 自动续期）”，不要为了文案强行引入 Spring Session。
- [ ] **P2：登录态并发/过期测试**
  - 多实例共享 Token；TTL 续期；登出后失效。

---

## 5. 点赞与关注（P1）

### 5.1 已实现

- [x] 点赞：`blog:liked:{blogId}` ZSet，Top5 按时间
- [x] 关注：`follows:{userId}` Set，`SINTER` 求共同关注
- [x] 点赞数 DB `liked` 字段增减
- [x] 关注幂等 + `uk_user_follow` 唯一索引（2026-12-04）
  - 证据：`FollowIntegrationTest` 重复关注只 1 条、重复取关 0 条、唯一索引挡第二条

### 5.2 待补

- [x] **P1：`tb_follow` 唯一索引**
  - 建议：`UNIQUE KEY uk_user_follow(user_id, follow_user_id)`。
  - 验收：重复关注不产生第二条记录。
  - 证据：`V20261204_01__add_uk_user_follow.sql`；本地 `SHOW INDEX` 可见；`FollowIntegrationTest` 第二条插入抛 `DuplicateKeyException`。
- [x] **P1：关注接口幂等**
  - 现状：`FollowServiceImpl.follow` 直接 save，重复调用可能重复插入。
  - 做法：先查后插 + 唯一索引兜底；返回统一结果。
  - 证据：重复关注只 1 条、重复取关 0 条；Redis `SADD/SREM` 幂等。
- [ ] **P2：点赞一致性**
  - 现状：DB `liked + 1` 与 Redis ZADD 不是原子操作。
  - 做法：失败补偿/重试；至少补测试说明最终一致策略。

---

## 6. 运维与可验证性（P0/P1）

- [ ] **P0：配置外置**
  - MySQL、Redis、Redisson、上传目录全部走 `application-local.yaml` / 环境变量。
  - 删除硬编码 IP、密码、`D:\lesson\nginx...` 路径。
- [ ] **P0：README**
  - 架构图、启动步骤、API 列表、Redis key 表、压测结果。
- [ ] **P0：JMeter 脚本与结果**
  - `jmeter/*.jmx`、结果 CSV、关键截图；数字写入 `docs/MEASUREMENTS.md`。
- [ ] **P1：Dockerfile + docker-compose**
  - MySQL + Redis + App 一键启动；注意初始化 SQL 挂载。
- [ ] **P1：Nginx 配置**
  - 静态资源 + 反向代理；与 `SystemConstants.IMAGE_UPLOAD_DIR` 对齐。
- [ ] **P1：集成测试**
  - 秒杀并发、缓存穿透/击穿、Feed 分页、logout。
  - 优先用 Testcontainers；如果环境不允许，至少写可重复的脚本。
- [ ] **P2：API 文档**
  - Knife4j / OpenAPI；标注需要登录的接口。
- [ ] **P2：日志与异常**
  - 关键链路 traceId；全局异常统一返回。

---

## 8. Agent 权威层（项目三对接，2026-12-07 新增）

> 项目三的 Agent 只能通过 HTTP 调用本层，不能直接读写数据库。
> 契约见 `D:\Code\portfolio-docs\agent-api-contract.md`。

### 8.1 已完成

- [x] **接口**：`/api/agent/**`，7 个端点（查订单列表、查订单、查物流、查退款列表、申请退款、取消订单、查退款状态）
- [x] **服务鉴权**：`X-Service-Token` 拦截器，与用户登录态叠加；未配置时 fail-closed 503
- [x] **人工确认令牌**：HMAC-SHA256，绑定 orderId + userId + 过期时间（`ConfirmationTokenService`）
- [x] **幂等**：`tb_agent_idempotency`（scope + key 唯一索引，request_hash 防同键不同体）
- [x] **退款状态机**：`PAID → REFUNDING → REFUNDED`、`UNPAID → CANCELLED`
- [x] **一单一个进行中退款**：行锁 + 条件更新 + `uk_order_active` 唯一索引三层防线
- [x] **审计**：`tb_agent_audit_log` 记录操作人与结果，best-effort 不影响主流程
- [x] **测试**：`ConfirmationTokenServiceTest`（9 例，纯单测，已通过）；
      `AgentRefundIntegrationTest`（8 例，幂等/越权/超窗/取消，已在真实 MySQL/Redis 通过）
- [x] **幂等重放类型一致**：修复重放响应 `refundId/orderId` 被 Jackson 反序列化成 Integer、
      与首次响应 Long 不一致的问题（2026-12-08 集成测试发现）

### 8.2 待补

- [ ] **退款金额与支付流水**：当前取券的 `payValue`，没有真实支付流水表
- [ ] **人工拒绝（REJECTED）入口**：目前只有 Agent 提交与自动完成，没有客服驳回接口
- [ ] **越权收紧**：`/voucher/**`、`/shop/**` 写接口仍免登录（历史遗留），Agent 路径不受影响

### 8.3 验收

- 同一 `X-Idempotency-Key` 重复 10 次 → 1 条退款记录，后续请求返回 `idempotentReplay=true`
- 用户 A 的 token 操作用户 B 的订单 → 403 `FORBIDDEN`，退款表无新增
- 支付时间超过 7 天的订单申请退款 → 422 `BUSINESS_RULE_VIOLATION`
- 缺 `X-Service-Token` → 403；服务端未配置令牌 → 503

---

## 9. 不建议做

- 不要为了“秒杀”引入 Kafka/RocketMQ：Redis Stream 已够，面试重点是把取舍讲清楚。
- 不要引入 Spring Cloud / 微服务：单机 + Redis 足够讲高并发。
- 不要把 RAG / Agent 代码放进本仓库：它们是独立服务，通过 HTTP 集成。
- 不要在没有压测数据时写 QPS / P99 / 缓存命中率。
- 不要用 JVM `synchronized` 替代分布式锁（单机演示可以，但不能作为最终方案）。
- 不要为了“简历写了 Spring Session”而强行引入 Spring Session；改简历表述更诚实。

---

## 10. 完成定义（DoD）

- [ ] P0 项全部完成。
- [ ] JMeter 数字齐全：并发、QPS、P99、零超卖、零重复、缓存命中率。
- [ ] `mvn test` 通过；关键并发场景有测试/压测证据。
- [ ] README + Docker/Nginx（至少 README + Docker）。
- [ ] 无硬编码密码、无提交生成物。
- [ ] `docs/MEASUREMENTS.md` 中每个数字都能对应到一次压测/测试。

> 记录模板（新建 `docs/MEASUREMENTS.md`）：
>
> | 日期 | 场景 | 并发 | QPS | P50 | P99 | 错误率 | 库存/订单 | 缓存命中率 | 备注 |
> |---|---|---|---|---|---|---|---|---|---|
> | 2026-xx-xx | 秒杀 | 500 |  |  |  |  |  | — |  |
> | 2026-xx-xx | 商铺详情 | 500 |  |  |  |  |  |  |  |
