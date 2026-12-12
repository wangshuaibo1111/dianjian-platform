#!/usr/bin/env bash
# 重置本地秒杀测试数据（仅限本地 Docker 环境，会删除订单！）。
#
# 用法（在仓库根目录执行）：
#   bash scripts/reset-seckill.sh 1 100
#
# 作用：
#   - 删除 tb_voucher_order 中该券的订单
#   - 把 tb_seckill_voucher.stock 重置为指定库存
#   - 重置 Redis seckill:stock / 删除 seckill:order
set -euo pipefail

VOUCHER_ID="${1:?usage: bash scripts/reset-seckill.sh <voucherId> [stock]}"
STOCK="${2:-100}"
MYSQL_CONTAINER="${MYSQL_CONTAINER:-dianjian-mysql}"
REDIS_CONTAINER="${REDIS_CONTAINER:-dianjian-redis}"
MYSQL_ROOT_PASSWORD="${MYSQL_ROOT_PASSWORD:-root}"

echo "WARNING: local dev only; deleting orders for voucher $VOUCHER_ID"
docker exec "$MYSQL_CONTAINER" mysql -uroot -p"$MYSQL_ROOT_PASSWORD" dianjian -e "
DELETE FROM tb_voucher_order WHERE voucher_id = $VOUCHER_ID;
UPDATE tb_seckill_voucher SET stock = $STOCK WHERE voucher_id = $VOUCHER_ID;
"
docker exec "$REDIS_CONTAINER" redis-cli SET "seckill:stock:$VOUCHER_ID" "$STOCK" >/dev/null
docker exec "$REDIS_CONTAINER" redis-cli DEL "seckill:order:$VOUCHER_ID" >/dev/null

echo "reset voucher $VOUCHER_ID to stock $STOCK"
