package com.dianjian.utils;

import cn.hutool.core.lang.UUID;
import cn.hutool.core.util.StrUtil;
import cn.hutool.json.JSONUtil;
import com.dianjian.config.CacheProperties;
import lombok.extern.slf4j.Slf4j;
import org.springframework.core.io.ClassPathResource;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;
import java.util.Collections;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.ThreadLocalRandom;
import java.util.concurrent.TimeUnit;
import java.util.function.Function;

import static com.dianjian.utils.RedisConstants.CACHE_NULL_TTL;
import static com.dianjian.utils.RedisConstants.LOCK_SHOP_KEY;
import static com.dianjian.utils.RedisConstants.LOCK_SHOP_TTL;

@Slf4j
@Component
public class CacheClient {

    private final StringRedisTemplate stringRedisTemplate;
    private final CacheProperties cacheProperties;
    private final CacheMetrics cacheMetrics;

    private static final ExecutorService CACHE_REBUILD_EXECUTOR = Executors.newFixedThreadPool(10);

    private static final DefaultRedisScript<Long> UNLOCK_SCRIPT;

    static {
        UNLOCK_SCRIPT = new DefaultRedisScript<>();
        UNLOCK_SCRIPT.setLocation(new ClassPathResource("unlock.lua"));
        UNLOCK_SCRIPT.setResultType(Long.class);
    }

    public CacheClient(StringRedisTemplate stringRedisTemplate,
                       CacheProperties cacheProperties,
                       CacheMetrics cacheMetrics) {
        this.stringRedisTemplate = stringRedisTemplate;
        this.cacheProperties = cacheProperties;
        this.cacheMetrics = cacheMetrics;
    }

    /**
     * 写普通缓存，TTL 加 0–ttlJitterSeconds 的随机抖动，避免批量 key 同时过期。
     *
     * <p>大白话：给每个 key 的过期时间加一点随机偏移，
     * 不要让大家在同一秒集体过期，把 DB 打穿。
     */
    public void set(String key, Object value, Long time, TimeUnit unit) {
        long baseSeconds = unit.toSeconds(time);
        long jitterSeconds = 0L;
        long maxJitter = cacheProperties.getTtlJitterSeconds();
        if (maxJitter > 0) {
            jitterSeconds = ThreadLocalRandom.current().nextLong(maxJitter + 1);
        }
        stringRedisTemplate.opsForValue()
                .set(key, JSONUtil.toJsonStr(value), baseSeconds + jitterSeconds, TimeUnit.SECONDS);
    }

    public void setWithLogicalExpire(String key, Object value, Long time, TimeUnit unit) {
        RedisData redisData = new RedisData();
        redisData.setData(value);
        redisData.setExpireTime(LocalDateTime.now().plusSeconds(unit.toSeconds(time)));
        // 逻辑过期：不设置 Redis 物理 TTL
        stringRedisTemplate.opsForValue().set(key, JSONUtil.toJsonStr(redisData));
    }

    /**
     * 兼容历史上“热点店铺逻辑过期”写进来的缓存结构。
     *
     * <p>逻辑过期缓存的外层是 {@code {"data": ..., "expireTime": ...}}；
     * 如果配置从热点列表切回普通 Cache Aside，直接把外层当 Shop 反序列化
     * 会得到一个所有字段为 null 的空对象。识别到这种旧结构时删除并回源。</p>
     */
    private boolean isLogicalExpireEnvelope(String json) {
        try {
            cn.hutool.json.JSONObject object = JSONUtil.parseObj(json);
            return object.containsKey("data") && object.containsKey("expireTime");
        } catch (Exception e) {
            return false;
        }
    }

    public <R, ID> R queryWithPassThrough(
            String keyPrefix, ID id, Class<R> type, Function<ID, R> dbFallback, Long time, TimeUnit unit) {
        String key = keyPrefix + id;
        String json = stringRedisTemplate.opsForValue().get(key);
        if (StrUtil.isNotBlank(json) && isLogicalExpireEnvelope(json)) {
            log.warn("legacy logical-expire envelope found in pass-through cache, key={}, will reload", key);
            stringRedisTemplate.delete(key);
            json = null;
        }
        if (StrUtil.isNotBlank(json)) {
            cacheMetrics.hit();
            return JSONUtil.toBean(json, type);
        }
        // 空值缓存
        if (json != null) {
            cacheMetrics.nullHit();
            return null;
        }

        cacheMetrics.miss();
        cacheMetrics.dbLoad();
        R r = dbFallback.apply(id);
        if (r == null) {
            stringRedisTemplate.opsForValue().set(key, "", CACHE_NULL_TTL, TimeUnit.MINUTES);
            return null;
        }
        this.set(key, r, time, unit);
        return r;
    }

    /**
     * 逻辑过期：热点 key 不设物理 TTL，过期后先返回旧值，后台异步重建。
     *
     * <p>大白话：缓存里存一个“保质期”字段，Redis 不主动删它。
     * 过期后先把旧值返回给用户，后台再悄悄更新；用户不用等，热点 key 也不会同时打 DB。
     */
    public <R, ID> R queryWithLogicalExpire(
            String keyPrefix, ID id, Class<R> type, Function<ID, R> dbFallback, Long time, TimeUnit unit) {
        String key = keyPrefix + id;
        String json = stringRedisTemplate.opsForValue().get(key);

        // key 不存在：冷启动，同步回源并写入逻辑过期结构
        if (json == null) {
            cacheMetrics.miss();
            return loadLogical(key, id, type, dbFallback, time, unit);
        }
        // 空值缓存
        if (json.isEmpty()) {
            cacheMetrics.nullHit();
            return null;
        }

        RedisData redisData;
        try {
            redisData = JSONUtil.toBean(json, RedisData.class);
        } catch (Exception e) {
            log.warn("cache json parse failed, key={}, will reload", key, e);
            cacheMetrics.miss();
            stringRedisTemplate.delete(key);
            return loadLogical(key, id, type, dbFallback, time, unit);
        }
        if (redisData == null || redisData.getExpireTime() == null || redisData.getData() == null) {
            cacheMetrics.miss();
            stringRedisTemplate.delete(key);
            return loadLogical(key, id, type, dbFallback, time, unit);
        }

        R value;
        try {
            value = JSONUtil.toBean(JSONUtil.toJsonStr(redisData.getData()), type);
        } catch (Exception e) {
            log.warn("cache data parse failed, key={}, will reload", key, e);
            cacheMetrics.miss();
            stringRedisTemplate.delete(key);
            return loadLogical(key, id, type, dbFallback, time, unit);
        }

        if (redisData.getExpireTime().isAfter(LocalDateTime.now())) {
            cacheMetrics.hit();
            return value;
        }

        // 已逻辑过期：先返回旧值，只有一个线程拿到锁并异步重建
        cacheMetrics.hit();
        cacheMetrics.stale();
        String lockKey = LOCK_SHOP_KEY + id;
        String token = tryLock(lockKey);
        if (token != null) {
            try {
                CACHE_REBUILD_EXECUTOR.submit(() -> {
                    try {
                        cacheMetrics.dbLoad();
                        R newValue = dbFallback.apply(id);
                        if (newValue != null) {
                            setWithLogicalExpire(key, newValue, time, unit);
                        } else {
                            stringRedisTemplate.opsForValue()
                                    .set(key, "", CACHE_NULL_TTL, TimeUnit.MINUTES);
                        }
                    } catch (Exception e) {
                        log.error("rebuild cache failed, key={}", key, e);
                    } finally {
                        unlock(lockKey, token);
                    }
                });
                cacheMetrics.rebuild();
            } catch (Exception e) {
                unlock(lockKey, token);
                log.error("submit cache rebuild task failed, key={}", key, e);
            }
        }
        return value;
    }

    /**
     * 冷启动：key 不存在时，加锁回源并写入逻辑过期结构。
     */
    private <R, ID> R loadLogical(String key, ID id, Class<R> type,
                                  Function<ID, R> dbFallback, Long time, TimeUnit unit) {
        String lockKey = LOCK_SHOP_KEY + id;
        String token = tryLock(lockKey);
        if (token != null) {
            try {
                cacheMetrics.dbLoad();
                R r = dbFallback.apply(id);
                if (r == null) {
                    stringRedisTemplate.opsForValue().set(key, "", CACHE_NULL_TTL, TimeUnit.MINUTES);
                    return null;
                }
                setWithLogicalExpire(key, r, time, unit);
                return r;
            } finally {
                unlock(lockKey, token);
            }
        }

        // 其他线程正在加载：短暂等待后重读，最后兜底查 DB
        for (int i = 0; i < 5; i++) {
            try {
                Thread.sleep(50);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                break;
            }
            String json = stringRedisTemplate.opsForValue().get(key);
            if (json != null && json.isEmpty()) {
                return null;
            }
            if (json == null) {
                continue;
            }
            try {
                RedisData redisData = JSONUtil.toBean(json, RedisData.class);
                if (redisData != null && redisData.getData() != null) {
                    return JSONUtil.toBean(JSONUtil.toJsonStr(redisData.getData()), type);
                }
            } catch (Exception ignored) {
                // fall through to DB
            }
        }
        cacheMetrics.dbLoad();
        return dbFallback.apply(id);
    }

    /**
     * 互斥锁重建：只有拿到锁的线程回源；拿不到锁时直接回源，避免递归和阻塞。
     */
    public <R, ID> R queryWithMutex(
            String keyPrefix, ID id, Class<R> type, Function<ID, R> dbFallback, Long time, TimeUnit unit) {
        String key = keyPrefix + id;
        String json = stringRedisTemplate.opsForValue().get(key);
        if (StrUtil.isNotBlank(json) && isLogicalExpireEnvelope(json)) {
            log.warn("legacy logical-expire envelope found in mutex cache, key={}, will reload", key);
            stringRedisTemplate.delete(key);
            json = null;
        }
        if (StrUtil.isNotBlank(json)) {
            cacheMetrics.hit();
            return JSONUtil.toBean(json, type);
        }
        if (json != null) {
            cacheMetrics.nullHit();
            return null;
        }
        cacheMetrics.miss();

        String lockKey = LOCK_SHOP_KEY + id;
        String token = null;
        for (int i = 0; i < 5; i++) {
            token = tryLock(lockKey);
            if (token != null) {
                break;
            }
            try {
                Thread.sleep(50);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
                break;
            }
        }

        if (token == null) {
            cacheMetrics.dbLoad();
            R r = dbFallback.apply(id);
            if (r == null) {
                stringRedisTemplate.opsForValue().set(key, "", CACHE_NULL_TTL, TimeUnit.MINUTES);
            } else {
                set(key, r, time, unit);
            }
            return r;
        }

        try {
            cacheMetrics.dbLoad();
            R r = dbFallback.apply(id);
            if (r == null) {
                stringRedisTemplate.opsForValue().set(key, "", CACHE_NULL_TTL, TimeUnit.MINUTES);
                return null;
            }
            set(key, r, time, unit);
            return r;
        } finally {
            unlock(lockKey, token);
        }
    }

    /**
     * @return 锁 token；null 表示没拿到锁
     */
    private String tryLock(String key) {
        String token = UUID.randomUUID().toString(true);
        Boolean flag = stringRedisTemplate.opsForValue()
                .setIfAbsent(key, token, LOCK_SHOP_TTL, TimeUnit.SECONDS);
        return Boolean.TRUE.equals(flag) ? token : null;
    }

    /**
     * 只释放自己加的锁，避免误删其他线程的锁。
     */
    private void unlock(String key, String token) {
        stringRedisTemplate.execute(UNLOCK_SCRIPT, Collections.singletonList(key), token);
    }
}
