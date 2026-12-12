# 秒杀 JMeter 压测

> 仅用于本地/测试环境。压测会真实写订单，先确认库名不是生产库。

## 1. 准备

```bash
# 依赖
docker compose up -d

# 启动应用（任选其一）
conda run -n dianjian mvn spring-boot:run
# 或
conda run -n dianjian java -jar target/dianjian-0.0.1-SNAPSHOT.jar
```

创建一张秒杀券（stock=100），拿到 `voucherId`。可以调 `POST /voucher/seckill`，也可以直接在测试库插入。

## 2. 生成 token

```bash
bash scripts/gen-tokens.sh 500 <voucherId>
```

会生成 `jmeter/data/tokens.csv`：

```text
token,voucherId
<token1>,<voucherId>
...
```

> `jmeter/data/*.csv` 已在 `.gitignore` 中，不会提交。

## 3. 重置数据

```bash
bash scripts/reset-seckill.sh <voucherId> 100
```

会删除该券的历史订单，把 DB/Redis 库存重置为 100。

## 4. 运行

在仓库根目录执行（CSV 路径是相对路径）：

```bash
mkdir -p results

# 500 并发
jmeter -n -t jmeter/seckill.jmx -Jthreads=500 -Jramp=1 \
  -l results/seckill-500.csv -e -o results/seckill-500-report

# 1000 并发（需要 1000 行 token）
jmeter -n -t jmeter/seckill.jmx -Jthreads=1000 -Jramp=1 \
  -l results/seckill-1000.csv -e -o results/seckill-1000-report

# 用 JMeter CSV 计算 QPS / P50 / P99
python scripts/jmeter-stats.py results/seckill-500.csv
```

- 线程数用 `-Jthreads` 传，Ramp-up 用 `-Jramp` 传，不用改 JMX。
- CSV 第一行是表头，JMX 已设置 `ignoreFirstLine=true`。
- 同一用户并发：把 `tokens.csv` 写成 10 行同一个 token/voucherId，再跑 `-Jthreads=10`。

## 5. 校验（比 JMeter 报告更重要）

接口对“库存不足/重复下单”也返回 HTTP 200，所以 **JMeter 的错误率不能代表业务成功率**。以 DB/Redis 为准：

```bash
# 订单数、重复订单
docker exec dianjian-mysql mysql -uroot -proot dianjian -e "
SELECT COUNT(*) AS orders FROM tb_voucher_order WHERE voucher_id = <voucherId>;
SELECT user_id, COUNT(*) c FROM tb_voucher_order WHERE voucher_id = <voucherId> GROUP BY user_id HAVING c > 1;
"

# 最终库存
docker exec dianjian-mysql mysql -uroot -proot dianjian -e \
  "SELECT stock FROM tb_seckill_voucher WHERE voucher_id = <voucherId>;"
docker exec dianjian-redis redis-cli GET seckill:stock:<voucherId>

# pending 应为 0
docker exec dianjian-redis redis-cli XPENDING stream.orders g1
```

验收：

- 库存 100、500 并发：最终库存 0、订单 100、重复订单 0；
- 同一用户 10 并发：订单 1；
- QPS / P50 / P99 / 错误率从 `results/seckill-report` 读取，写入 `docs/MEASUREMENTS.md`。

## 6. 记录

把结果填进 [docs/MEASUREMENTS.md](../docs/MEASUREMENTS.md) 第 1 节，附上：

- 测试日期、commit、机器配置；
- 线程数、Ramp-up、持续时间；
- QPS、P50、P99、HTTP 错误率；
- 最终库存、订单数、重复订单数；
- `XPENDING` 结果。
