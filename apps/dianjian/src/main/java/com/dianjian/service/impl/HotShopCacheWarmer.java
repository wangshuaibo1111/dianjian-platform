package com.dianjian.service.impl;

import com.dianjian.config.CacheProperties;
import com.dianjian.entity.Shop;
import com.dianjian.service.IShopService;
import com.dianjian.utils.CacheClient;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.stereotype.Component;

import java.util.List;
import java.util.concurrent.TimeUnit;

import static com.dianjian.utils.RedisConstants.CACHE_SHOP_KEY;

/**
 * 启动时预热热点商铺的逻辑过期缓存。
 *
 * <p>大白话：热点商铺提前把“旧值 + 保质期”放进 Redis，
 * 第一个用户来的时候就不用冷启动查 DB。
 */
@Slf4j
@Component
public class HotShopCacheWarmer implements ApplicationRunner {

    private final CacheProperties cacheProperties;
    private final IShopService shopService;
    private final CacheClient cacheClient;

    public HotShopCacheWarmer(CacheProperties cacheProperties,
                              IShopService shopService,
                              CacheClient cacheClient) {
        this.cacheProperties = cacheProperties;
        this.shopService = shopService;
        this.cacheClient = cacheClient;
    }

    @Override
    public void run(ApplicationArguments args) {
        List<Long> hotShopIds = cacheProperties.getHotShopIds();
        if (hotShopIds == null || hotShopIds.isEmpty()) {
            log.info("hot shop cache warm skipped, hotShopIds is empty");
            return;
        }

        int warmed = 0;
        for (Long id : hotShopIds) {
            try {
                Shop shop = shopService.getById(id);
                if (shop == null) {
                    log.warn("hot shop not found, id={}", id);
                    continue;
                }
                cacheClient.setWithLogicalExpire(
                        CACHE_SHOP_KEY + id,
                        shop,
                        cacheProperties.getHotShopLogicalTtlSeconds(),
                        TimeUnit.SECONDS);
                warmed++;
            } catch (Exception e) {
                log.error("warm hot shop failed, id={}", id, e);
            }
        }
        log.info("hot shop cache warmed, requested={}, warmed={}", hotShopIds.size(), warmed);
    }
}
