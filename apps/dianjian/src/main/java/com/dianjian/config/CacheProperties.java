package com.dianjian.config;

import lombok.Data;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.List;

/**
 * 缓存相关配置。
 */
@Data
@Component
@ConfigurationProperties(prefix = "dianjian.cache")
public class CacheProperties {

    /**
     * 热点商铺白名单；为空时全部走普通缓存。
     */
    private List<Long> hotShopIds = new ArrayList<>();

    /**
     * 热点商铺逻辑过期时间（秒），只写 expireTime，不设 Redis 物理 TTL。
     */
    private long hotShopLogicalTtlSeconds = 1200;

    /**
     * 普通缓存 TTL 随机抖动秒数，防止批量 key 同时过期。
     */
    private long ttlJitterSeconds = 300;

    /**
     * 更新后延迟二次删除缓存的毫秒数。
     */
    private long delayedDeleteMs = 500;

    private Bloom bloom = new Bloom();

    @Data
    public static class Bloom {

        private long expectedInsertions = 10000;

        private double fpp = 0.01;

        /**
         * 布隆过滤器重建间隔（毫秒）。
         */
        private long reloadIntervalMs = 300000;
    }
}
