package com.dianjian.utils;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.google.common.hash.BloomFilter;
import com.google.common.hash.Funnels;
import com.dianjian.config.CacheProperties;
import com.dianjian.entity.Shop;
import com.dianjian.mapper.ShopMapper;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import javax.annotation.PostConstruct;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/**
 * 商铺 BloomFilter：启动加载 tb_shop.id，定时重建。
 *
 * <p>大白话：它是缓存/DB 前面的一张“快速名单”。
 * 名单说“肯定没有”，就直接拒绝，不用查 Redis/DB；
 * 名单说“可能有”，再走正常缓存流程。名单会有误判，所以不能替代空值缓存。
 */
@Slf4j
@Component
public class ShopBloomFilter {

    private final ShopMapper shopMapper;
    private final CacheProperties cacheProperties;

    private volatile BloomFilter<Long> filter;
    private volatile boolean ready = false;

    /**
     * 快照之后新增的商铺 ID。
     * 重载时合并进新过滤器，避免“刚新增的商铺”在重载竞态中被误杀。
     * 只在 synchronized(this) 中访问。
     */
    private final Set<Long> recentlyAdded = new HashSet<>();

    public ShopBloomFilter(ShopMapper shopMapper, CacheProperties cacheProperties) {
        this.shopMapper = shopMapper;
        this.cacheProperties = cacheProperties;
    }

    @PostConstruct
    public void init() {
        reload();
    }

    /**
     * 从 DB 全量重建；失败时保留旧过滤器，避免把正常请求全拦掉。
     */
    @Scheduled(fixedDelayString = "${dianjian.cache.bloom.reload-interval-ms:300000}")
    public void reload() {
        try {
            List<Shop> shops = shopMapper.selectList(new QueryWrapper<Shop>().select("id"));
            CacheProperties.Bloom bloom = cacheProperties.getBloom();
            long expectedInsertions = Math.max(bloom.getExpectedInsertions(), shops.size() * 2L);
            BloomFilter<Long> newFilter = BloomFilter.create(
                    Funnels.longFunnel(), expectedInsertions, bloom.getFpp());

            for (Shop shop : shops) {
                if (shop.getId() != null) {
                    newFilter.put(shop.getId());
                }
            }

            synchronized (this) {
                // 合并重载期间新增的商铺，避免新商铺被新过滤器误杀
                for (Long id : recentlyAdded) {
                    newFilter.put(id);
                }
                this.filter = newFilter;
                this.ready = true;
                this.recentlyAdded.clear();
            }
            log.info("shop bloom filter loaded, shops={}, expectedInsertions={}, fpp={}",
                    shops.size(), expectedInsertions, bloom.getFpp());
        } catch (Exception e) {
            // fail-open：保留旧过滤器；如果从未加载成功，mightContain 返回 true
            log.error("shop bloom filter reload failed, keep previous filter", e);
        }
    }

    /**
     * @return false 表示“肯定不存在”；true 表示“可能存在”或过滤器未就绪（fail-open）
     */
    public boolean mightContain(Long id) {
        if (id == null) {
            return false;
        }
        BloomFilter<Long> current = this.filter;
        if (!ready || current == null) {
            return true;
        }
        return current.mightContain(id);
    }

    public synchronized void put(Long id) {
        if (id == null) {
            return;
        }
        recentlyAdded.add(id);
        BloomFilter<Long> current = this.filter;
        if (current != null) {
            current.put(id);
        }
    }
}
