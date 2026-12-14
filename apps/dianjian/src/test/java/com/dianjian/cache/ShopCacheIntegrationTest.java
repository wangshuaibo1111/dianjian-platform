package com.dianjian.cache;

import com.dianjian.dto.Result;
import com.dianjian.entity.Shop;
import com.dianjian.service.IShopService;
import com.dianjian.utils.CacheClient;
import com.dianjian.utils.ShopBloomFilter;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.data.redis.core.StringRedisTemplate;

import javax.annotation.Resource;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

import static com.dianjian.utils.RedisConstants.CACHE_SHOP_KEY;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * 缓存集成测试。
 *
 * <p>需要本地 MySQL/Redis 和 migration：
 * <pre>
 * RUN_INTEGRATION_TESTS=true \
 * DB_URL='jdbc:mysql://127.0.0.1:3307/dianjian?useSSL=false&serverTimezone=UTC&allowPublicKeyRetrieval=true' \
 * DB_USERNAME=root DB_PASSWORD=root REDIS_HOST=127.0.0.1 REDIS_PORT=6379 \
 * mvn -q -Dtest=ShopCacheIntegrationTest test
 * </pre>
 */
@EnabledIfEnvironmentVariable(named = "RUN_INTEGRATION_TESTS", matches = "true")
@SpringBootTest
class ShopCacheIntegrationTest {

    @Resource
    private IShopService shopService;
    @Resource
    private CacheClient cacheClient;
    @Resource
    private ShopBloomFilter shopBloomFilter;
    @Resource
    private StringRedisTemplate stringRedisTemplate;

    @Test
    void passThroughShouldHitRedisOnSecondRead() {
        String key = CACHE_SHOP_KEY + 2L;
        stringRedisTemplate.delete(key);

        Result first = shopService.queryById(2L);
        assertTrue(Boolean.TRUE.equals(first.getSuccess()), "首次读应该回源 DB");
        assertTrue(Boolean.TRUE.equals(stringRedisTemplate.hasKey(key)), "首次读后应该写缓存");

        Result second = shopService.queryById(2L);
        assertTrue(Boolean.TRUE.equals(second.getSuccess()), "第二次读应该命中缓存");
        stringRedisTemplate.delete(key);
    }

    @Test
    void passThroughShouldDiscardLegacyLogicalExpireEnvelope() {
        String key = CACHE_SHOP_KEY + 2L;
        stringRedisTemplate.delete(key);
        try {
            // 模拟旧版本热点缓存写入的外层结构；普通 Cache Aside 不能把它当 Shop。
            Shop legacy = new Shop();
            legacy.setId(2L);
            legacy.setName("legacy-wrapper");
            cacheClient.setWithLogicalExpire(key, legacy, 60L, TimeUnit.SECONDS);

            Result result = shopService.queryById(2L);
            assertTrue(Boolean.TRUE.equals(result.getSuccess()), "遇到旧逻辑过期结构应回源 DB");
            Shop shop = (Shop) result.getData();
            assertNotNull(shop);
            assertNotNull(shop.getName(), "不能把逻辑过期外层反序列化成空对象");
            assertFalse(shop.getName().isEmpty());

            String cached = stringRedisTemplate.opsForValue().get(key);
            assertNotNull(cached);
            assertFalse(cached.contains("expireTime"), "回源后应写回普通 Cache Aside 结构");
        } finally {
            stringRedisTemplate.delete(key);
        }
    }

    @Test
    void bloomFilterShouldBlockMissingShop() {
        assertFalse(shopBloomFilter.mightContain(999999L), "999999 应该被 Bloom 判定为不存在");
        Result result = shopService.queryById(999999L);
        assertFalse(Boolean.TRUE.equals(result.getSuccess()));
        assertFalse(Boolean.TRUE.equals(stringRedisTemplate.hasKey(CACHE_SHOP_KEY + 999999L)),
                "被 Bloom 拦截后不应写缓存");
    }

    @Test
    void nullCacheShouldBeWrittenForMissingRow() {
        Shop shop = createShop("null-cache-test-" + System.nanoTime());
        Long id = shop.getId();
        shopService.removeById(id);

        String key = CACHE_SHOP_KEY + id;
        try {
            Result first = shopService.queryById(id);
            assertFalse(Boolean.TRUE.equals(first.getSuccess()), "DB 没有该商铺，应该返回失败");
            assertEquals("", stringRedisTemplate.opsForValue().get(key), "应该写入空值缓存");

            Result second = shopService.queryById(id);
            assertFalse(Boolean.TRUE.equals(second.getSuccess()), "第二次应该命中空值缓存");
        } finally {
            stringRedisTemplate.delete(key);
        }
    }

    @Test
    void logicalExpireShouldRebuildInBackground() throws InterruptedException {
        long id = 900001L;
        String keyPrefix = "test:logical:";
        String key = keyPrefix + id;
        Shop shop = new Shop();
        shop.setId(id);
        shop.setName("logical-expire-test");
        cacheClient.setWithLogicalExpire(key, shop, 1L, TimeUnit.SECONDS);

        try {
            Thread.sleep(1200L);
            AtomicInteger loads = new AtomicInteger();
            Shop result = cacheClient.queryWithLogicalExpire(
                    keyPrefix, id, Shop.class,
                    keyArg -> {
                        loads.incrementAndGet();
                        return shop;
                    },
                    60L, TimeUnit.SECONDS);

            assertNotNull(result, "逻辑过期后应该先返回旧值");
            assertEquals("logical-expire-test", result.getName());

            long deadline = System.currentTimeMillis() + 3000L;
            while (loads.get() == 0 && System.currentTimeMillis() < deadline) {
                Thread.sleep(50L);
            }
            assertTrue(loads.get() >= 1, "应该触发后台回源重建");
            assertTrue(Boolean.TRUE.equals(stringRedisTemplate.hasKey(key)), "重建后 key 应该存在");
            assertEquals(-1L, stringRedisTemplate.getExpire(key, TimeUnit.SECONDS),
                    "逻辑过期不应该有物理 TTL");
        } finally {
            stringRedisTemplate.delete(key);
        }
    }

    @Test
    void updateShouldEvictAfterCommitAndDelay() throws InterruptedException {
        Shop shop = createShop("evict-test-" + System.nanoTime());
        Long id = shop.getId();
        String key = CACHE_SHOP_KEY + id;

        try {
            shopService.queryById(id);
            assertTrue(Boolean.TRUE.equals(stringRedisTemplate.hasKey(key)), "更新前应该先有缓存");

            Shop update = new Shop();
            update.setId(id);
            update.setName("evict-test-updated");
            Result result = shopService.update(update);
            assertTrue(Boolean.TRUE.equals(result.getSuccess()));

            // 模拟“删缓存后又被读请求写回旧值”
            stringRedisTemplate.opsForValue().set(key, "{\"id\":" + id + ",\"name\":\"stale\"}");
            Thread.sleep(1200L);

            assertFalse(Boolean.TRUE.equals(stringRedisTemplate.hasKey(key)),
                    "延迟二次删除后 stale 缓存应该被清掉");

            Result after = shopService.queryById(id);
            assertTrue(Boolean.TRUE.equals(after.getSuccess()));
            assertEquals("evict-test-updated", ((Shop) after.getData()).getName(),
                    "再次查询应该拿到 DB 的新值");
        } finally {
            stringRedisTemplate.delete(key);
            shopService.removeById(id);
        }
    }

    private Shop createShop(String name) {
        Shop shop = new Shop();
        shop.setName(name);
        shop.setTypeId(1L);
        shop.setImages("x");
        shop.setArea("test");
        shop.setAddress("test");
        shop.setX(120.1);
        shop.setY(30.3);
        shop.setAvgPrice(10L);
        shop.setSold(0);
        shop.setComments(0);
        shop.setScore(45);
        shop.setOpenHours("10:00-22:00");
        Result result = shopService.saveShop(shop);
        assertTrue(Boolean.TRUE.equals(result.getSuccess()), "测试商铺应该创建成功");
        assertNotNull(shop.getId());
        return shop;
    }
}
