#!/usr/bin/env bash
# 生成 JMeter 登录 token CSV。
#
# 用法（在仓库根目录执行）：
#   bash scripts/gen-tokens.sh 500 1
#   COUNT=500 VOUCHER_ID=1 bash scripts/gen-tokens.sh
#
# 依赖：应用已启动、本地 Redis 容器 dianjian-redis、python。
set -euo pipefail

COUNT="${COUNT:-${1:-500}}"
VOUCHER_ID="${VOUCHER_ID:-${2:-}}"
BASE_URL="${BASE_URL:-http://127.0.0.1:8081}"
REDIS_CONTAINER="${REDIS_CONTAINER:-dianjian-redis}"
OUT="${OUT:-jmeter/data/tokens.csv}"

if [ -z "$VOUCHER_ID" ]; then
    echo "usage: bash scripts/gen-tokens.sh <count> <voucherId>" >&2
    exit 1
fi

mkdir -p "$(dirname "$OUT")"
echo "token,voucherId" > "$OUT"

for i in $(seq 1 "$COUNT"); do
    # 13800000001 ... 13800000500，符合手机号正则
    phone=$(printf '138%08d' "$i")
    curl --noproxy '*' -s -X POST "$BASE_URL/user/code?phone=$phone" >/dev/null
    code=$(docker exec "$REDIS_CONTAINER" redis-cli GET "login:code:$phone" | tr -d '\r')
    if [ -z "$code" ]; then
        echo "no code for $phone" >&2
        exit 1
    fi
    login=$(curl --noproxy '*' -s -X POST "$BASE_URL/user/login" \
        -H 'Content-Type: application/json' \
        -d "{\"phone\":\"$phone\",\"code\":\"$code\"}")
    token=$(printf '%s' "$login" | python -c 'import sys,json; print(json.load(sys.stdin).get("data",""))')
    if [ -z "$token" ]; then
        echo "login failed for $phone: $login" >&2
        exit 1
    fi
    echo "$token,$VOUCHER_ID" >> "$OUT"
    if [ $((i % 50)) -eq 0 ]; then
        echo "generated $i/$COUNT"
    fi
done

echo "wrote $OUT ($COUNT rows)"
