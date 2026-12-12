package com.dianjian.event;

import com.dianjian.config.CacheProperties;
import com.dianjian.utils.RedisConstants;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.scheduling.TaskScheduler;
import org.springframework.stereotype.Component;
import org.springframework.transaction.event.TransactionPhase;
import org.springframework.transaction.event.TransactionalEventListener;

import java.util.Date;

/**
 * 商铺缓存删除：事务提交后删一次，500ms 后再删一次。
 *
 * <p>大白话：先提交数据库，再把缓存删掉；过 500ms 再删一次，
 * 防止刚好有读请求把旧值又写回去。
 */
@Slf4j
@Component
public class ShopCacheEvictListener {

    private final StringRedisTemplate stringRedisTemplate;
    private final TaskScheduler taskScheduler;
    private final CacheProperties cacheProperties;

    public ShopCacheEvictListener(StringRedisTemplate stringRedisTemplate,
                                  TaskScheduler taskScheduler,
                                  CacheProperties cacheProperties) {
        this.stringRedisTemplate = stringRedisTemplate;
        this.taskScheduler = taskScheduler;
        this.cacheProperties = cacheProperties;
    }

    @TransactionalEventListener(phase = TransactionPhase.AFTER_COMMIT, fallbackExecution = true)
    public void onShopUpdated(ShopUpdatedEvent event) {
        Long shopId = event.getShopId();
        evict(shopId);
        try {
            taskScheduler.schedule(() -> evict(shopId),
                    new Date(System.currentTimeMillis() + cacheProperties.getDelayedDeleteMs()));
        } catch (Exception e) {
            log.error("schedule delayed cache evict failed, shopId={}", shopId, e);
        }
    }

    private void evict(Long shopId) {
        try {
            stringRedisTemplate.delete(RedisConstants.CACHE_SHOP_KEY + shopId);
            log.debug("shop cache evicted, shopId={}", shopId);
        } catch (Exception e) {
            log.error("evict shop cache failed, shopId={}", shopId, e);
        }
    }
}
