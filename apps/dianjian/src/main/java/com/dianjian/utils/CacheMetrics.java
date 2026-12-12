package com.dianjian.utils;

import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import org.springframework.stereotype.Component;

/**
 * 缓存指标。
 *
 * <p>命中率口径：hit / (hit + miss + null)。
 * stale 也算一次 hit（请求没有等 DB），另外单独计数。
 *
 * <p>大白话：hit 是“直接从 Redis 拿到了”，miss 是“缓存里没有”，
 * null 是“命中了空值缓存”。三个数一除，就知道缓存到底有没有用。
 */
@Component
public class CacheMetrics {

    private final Counter hit;
    private final Counter miss;
    private final Counter nullHit;
    private final Counter dbLoad;
    private final Counter rebuild;
    private final Counter stale;

    public CacheMetrics(MeterRegistry meterRegistry) {
        this.hit = meterRegistry.counter("cache.shop.hit");
        this.miss = meterRegistry.counter("cache.shop.miss");
        this.nullHit = meterRegistry.counter("cache.shop.null");
        this.dbLoad = meterRegistry.counter("cache.shop.db.load");
        this.rebuild = meterRegistry.counter("cache.shop.rebuild");
        this.stale = meterRegistry.counter("cache.shop.stale");
    }

    public void hit() {
        hit.increment();
    }

    public void miss() {
        miss.increment();
    }

    public void nullHit() {
        nullHit.increment();
    }

    public void dbLoad() {
        dbLoad.increment();
    }

    public void rebuild() {
        rebuild.increment();
    }

    public void stale() {
        stale.increment();
    }
}
