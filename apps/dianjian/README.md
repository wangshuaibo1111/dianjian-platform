# 店见（dianjian）

同城探店平台（店见）：商铺浏览、团购券秒杀、探店笔记、点赞、关注与 Feed 流推送。

> 当前是改造中的基线版本，P0 差距与整改计划见 [modify.md](modify.md) 和 [docs/PROJECT_1_GAP_CHECKLIST.md](docs/PROJECT_1_GAP_CHECKLIST.md)。

## 技术栈

- Java 8、Spring Boot 2.3.12、MyBatis-Plus 3.4.3
- MySQL、Redis（Spring Data Redis + Lettuce）、Redisson
- 秒杀：Lua 原子扣库存 + 一人一单 + Redis Stream 异步下单
- 缓存：Cache Aside、空值缓存、逻辑过期（改造中）
- Feed：ZSet 推模式 + 游标分页

## 本地启动

### 1. 创建 conda 环境（推荐）

项目自带 `environment.yml`（JDK 8 + Maven 3.10）：

```bash
conda env create -f environment.yml
conda activate dianjian
java -version   # 应为 1.8
mvn -version    # Maven 使用 JDK 8
```

环境已存在时更新：

```bash
conda env update -f environment.yml --prune
```

### 2. 启动依赖

```bash
docker compose up -d
```

Compose 会启动：

- MySQL 8.0：宿主机 `3307`（避免和本机 3306 冲突），库名 `dianjian`，首次启动自动执行 `dianjian.sql`
- Redis 7：宿主机 `6379`，开启 AOF

首次启动后，按文件名顺序执行 `src/main/resources/db/migration/*.sql`（例如唯一索引 migration）。

### 3. 配置环境变量

```bash
export DB_URL='jdbc:mysql://127.0.0.1:3307/dianjian?useSSL=false&serverTimezone=UTC&allowPublicKeyRetrieval=true'
export DB_USERNAME=root
export DB_PASSWORD=root
export REDIS_HOST=127.0.0.1
export REDIS_PORT=6379
export REDIS_PASSWORD=
export UPLOAD_DIR=./uploads/
```

也可以复制 `src/main/resources/application-local.example.yaml` 为 `application-local.yaml`，按本机情况修改后使用 `--spring.profiles.active=local` 启动。`application-local.yaml` 已被 `.gitignore` 忽略。

### 4. 启动应用

```bash
mvn spring-boot:run
```

默认端口：`8081`。

> 推荐使用上面的 conda 环境（JDK 8）。如果不用 conda 且本机只有 JDK 21，Lombok 1.18.20 会编译失败，
> 可临时使用 `mvn -Dlombok.version=1.18.34 ...`；正式验证仍建议 JDK 8。

## 测试

```bash
# 单元测试
mvn -q -Dtest=NormalTest test

# 秒杀集成测试：需要本地 MySQL(3307) + Redis(6379) 并已执行 migration
RUN_INTEGRATION_TESTS=true \
DB_URL='jdbc:mysql://127.0.0.1:3307/dianjian?useSSL=false&serverTimezone=UTC&allowPublicKeyRetrieval=true' \
DB_USERNAME=root DB_PASSWORD=root REDIS_HOST=127.0.0.1 REDIS_PORT=6379 \
mvn -q -Dtest=SeckillConcurrencyTest test
```

JMeter 压测步骤见 [jmeter/README.md](jmeter/README.md)。

## 提交前质量门

本项目接入了与 LangChainRAG 相同的“检查完再提交”策略：

- `.claude/settings.json` 注册 PreToolUse / PostToolUse 钩子；
- `.claude/hooks/quality-gate.sh` 拦截 `git commit`，要求两张通行证：
  - `.claude/.quality-gate/tester.json`：编译 + 可运行测试通过；
  - `.claude/.quality-gate/quality-engineer.json`：安全、注释、规范审查通过；
- 通行证 10 分钟内有效；`git push` 成功后由 `cleanup-passes.sh` 删除，下次提交必须重新检查。

通过 `gitcommit-agent` 子代理执行检查并提交，不要用 `--no-verify` 绕过。

## 文档

- [modify.md](modify.md)：P0 改造计划与文件改动清单
- [docs/PROJECT_1_GAP_CHECKLIST.md](docs/PROJECT_1_GAP_CHECKLIST.md)：现状与差距
- [docs/MEASUREMENTS.md](docs/MEASUREMENTS.md)：压测与测试记录
- [CLAUDE.md](CLAUDE.md)：本仓库的 Claude Code 工作指南

## 已知限制

- Redis Stream 是 at-most-once；Redis 数据丢失时可能丢在途订单，需要 AOF + 对账告警。
- 秒杀库存对账、事务边界、DB 唯一索引等 P0 项尚未全部完成，详见 `modify.md`。
- 缓存布隆过滤器、逻辑过期、随机 TTL 等尚未完成。
