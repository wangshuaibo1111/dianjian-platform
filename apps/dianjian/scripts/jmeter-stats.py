#!/usr/bin/env python
"""从 JMeter CSV 计算 QPS / P50 / P99。

用法：
    python scripts/jmeter-stats.py results/seckill-500.csv

注意：接口对“库存不足/重复下单”也返回 HTTP 200，
所以这里的错误率是 HTTP 错误率，不是业务成功率；
业务结果以 MySQL/Redis 为准。
"""
import csv
import sys


def percentile(sorted_values, p):
    if not sorted_values:
        return 0
    idx = int(round(p * (len(sorted_values) - 1)))
    idx = max(0, min(idx, len(sorted_values) - 1))
    return sorted_values[idx]


def main():
    if len(sys.argv) != 2:
        print("usage: python scripts/jmeter-stats.py <jmeter.csv>", file=sys.stderr)
        sys.exit(1)

    path = sys.argv[1]
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rows.append(row)

    if not rows:
        print("no samples")
        return

    elapsed = sorted(int(r["elapsed"]) for r in rows)
    total = len(rows)
    http_errors = sum(1 for r in rows if r.get("success", "").lower() != "true")
    start = min(int(r["timeStamp"]) for r in rows)
    end = max(int(r["timeStamp"]) + int(r["elapsed"]) for r in rows)
    duration = max((end - start) / 1000.0, 0.001)
    qps = total / duration

    print(f"samples={total}")
    print(f"http_errors={http_errors} ({(http_errors / total) * 100:.2f}%)")
    print(f"duration_s={duration:.3f}")
    print(f"qps={qps:.1f}")
    print(f"p50_ms={percentile(elapsed, 0.50)}")
    print(f"p99_ms={percentile(elapsed, 0.99)}")
    print(f"min_ms={elapsed[0]}")
    print(f"max_ms={elapsed[-1]}")
    print(f"avg_ms={sum(elapsed) / total:.1f}")


if __name__ == "__main__":
    main()
