package com.dianjian.service.impl;

import cn.hutool.core.util.StrUtil;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.dianjian.config.CacheProperties;
import com.dianjian.dto.Result;
import com.dianjian.entity.Shop;
import com.dianjian.event.ShopUpdatedEvent;
import com.dianjian.mapper.ShopMapper;
import com.dianjian.service.IShopService;
import com.dianjian.utils.CacheClient;
import com.dianjian.utils.ShopBloomFilter;
import com.dianjian.utils.SystemConstants;
import org.springframework.data.geo.Distance;
import org.springframework.data.geo.GeoResult;
import org.springframework.data.geo.GeoResults;
import org.springframework.data.redis.connection.RedisGeoCommands;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.domain.geo.GeoReference;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import javax.annotation.Resource;
import java.util.*;
import java.util.concurrent.TimeUnit;

import static com.dianjian.utils.RedisConstants.*;

/**
 * <p>
 *  服务实现类
 * </p>
 *
 * @author 虎哥
 * @since 2021-12-22
 */
@Service
public class ShopServiceImpl extends ServiceImpl<ShopMapper, Shop> implements IShopService {


    @Resource
    private StringRedisTemplate stringRedisTemplate;

    @Resource
    private CacheClient cacheClient;

    @Resource
    private ShopBloomFilter shopBloomFilter;

    @Resource
    private CacheProperties cacheProperties;

    @Resource
    private ApplicationEventPublisher eventPublisher;

    @Override
    public Result queryById(Long id) {
        // BloomFilter 第一层：明确不存在就直接返回，不查 Redis/DB
        if (!shopBloomFilter.mightContain(id)) {
            return Result.fail("店铺不存在！");
        }

        Shop shop;
        if (cacheProperties.getHotShopIds().contains(id)) {
            // 热点商铺：逻辑过期，过期先返回旧值，后台异步重建
            shop = cacheClient.queryWithLogicalExpire(
                    CACHE_SHOP_KEY, id, Shop.class, this::getById,
                    cacheProperties.getHotShopLogicalTtlSeconds(), TimeUnit.SECONDS);
        } else {
            // 普通商铺：Cache Aside + 空值缓存
            shop = cacheClient.queryWithPassThrough(
                    CACHE_SHOP_KEY, id, Shop.class, this::getById, CACHE_SHOP_TTL, TimeUnit.MINUTES);
        }

        if (shop == null) {
            return Result.fail("店铺不存在！");
        }
        return Result.ok(shop);
    }

    @Override
    public Result queryNearby(Double x, Double y, Integer limit) {
        if (x == null || y == null) {
            return Result.fail("经纬度不能为空");
        }
        int safeLimit = limit == null || limit < 1 ? 10 : Math.min(limit, 20);
        List<Shop> shops = list();
        shops.forEach(shop -> {
            if (shop.getX() != null && shop.getY() != null) {
                shop.setDistance(haversineMeters(y, x, shop.getY(), shop.getX()));
            } else {
                shop.setDistance(Double.MAX_VALUE);
            }
        });
        shops.sort(java.util.Comparator.comparing(Shop::getDistance));
        return Result.ok(shops.stream().limit(safeLimit).collect(java.util.stream.Collectors.toList()));
    }

    /** 经纬度距离，返回米；演示数据量很小，直接在 Java 内计算。 */
    private double haversineMeters(double lat1, double lng1, double lat2, double lng2) {
        double r = 6371000.0;
        double dLat = Math.toRadians(lat2 - lat1);
        double dLng = Math.toRadians(lng2 - lng1);
        double a = Math.sin(dLat / 2) * Math.sin(dLat / 2)
                + Math.cos(Math.toRadians(lat1)) * Math.cos(Math.toRadians(lat2))
                * Math.sin(dLng / 2) * Math.sin(dLng / 2);
        return 2 * r * Math.asin(Math.sqrt(a));
    }

    @Override
    public Result saveShop(Shop shop) {
        boolean saved = save(shop);
        if (!saved) {
            return Result.fail("新增商铺失败");
        }
        // 新商铺立即加入 BloomFilter，避免 reload 前被误判
        shopBloomFilter.put(shop.getId());
        return Result.ok(shop.getId());
    }

    @Override
    @Transactional
    public Result update(Shop shop) {
        Long id = shop.getId();
        if (id == null) {
            return Result.fail("店铺id不能为空");
        }
        Shop existing = getById(id);
        if (existing == null) {
            return Result.fail("店铺不存在");
        }
        updateById(shop);
        // 事务提交后由 ShopCacheEvictListener 删除缓存，并延迟 500ms 再删一次
        eventPublisher.publishEvent(new ShopUpdatedEvent(id));
        return Result.ok();
    }

    @Override
    public Result queryShopByType(Integer typeId, Integer current, Double x, Double y) {
        // 1.判断是否需要根据坐标查询
        if (x == null || y == null) {
            // 不需要坐标查询，按数据库查询
            Page<Shop> page = query()
                    .eq("type_id", typeId)
                    .page(new Page<>(current, SystemConstants.DEFAULT_PAGE_SIZE));
            // 返回数据
            return Result.ok(page.getRecords());
        }

        // 2.计算分页参数
        int from = (current - 1) * SystemConstants.DEFAULT_PAGE_SIZE;
        int end = current * SystemConstants.DEFAULT_PAGE_SIZE;

        // 3.查询redis、按照距离排序、分页。结果：shopId、distance
        String key = SHOP_GEO_KEY + typeId;
        GeoResults<RedisGeoCommands.GeoLocation<String>> results = stringRedisTemplate.opsForGeo() // GEOSEARCH key BYLONLAT x y BYRADIUS 10 WITHDISTANCE
                .search(
                        key,
                        GeoReference.fromCoordinate(x, y),
                        new Distance(5000),
                        RedisGeoCommands.GeoSearchCommandArgs.newGeoSearchArgs().includeDistance().limit(end)
                );
        // 4.解析出id
        if (results == null) {
            return Result.ok(Collections.emptyList());
        }
        List<GeoResult<RedisGeoCommands.GeoLocation<String>>> list = results.getContent();
        if (list.size() <= from) {
            // 没有下一页了，结束
            return Result.ok(Collections.emptyList());
        }
        // 4.1.截取 from ~ end的部分
        List<Long> ids = new ArrayList<>(list.size());
        Map<String, Distance> distanceMap = new HashMap<>(list.size());
        list.stream().skip(from).forEach(result -> {
            // 4.2.获取店铺id
            String shopIdStr = result.getContent().getName();
            ids.add(Long.valueOf(shopIdStr));
            // 4.3.获取距离
            Distance distance = result.getDistance();
            distanceMap.put(shopIdStr, distance);
        });
        // 5.根据id查询Shop
        String idStr = StrUtil.join(",", ids);
        List<Shop> shops = query().in("id", ids).last("ORDER BY FIELD(id," + idStr + ")").list();
        for (Shop shop : shops) {
            shop.setDistance(distanceMap.get(shop.getId().toString()).getValue());
        }
        // 6.返回
        return Result.ok(shops);
    }
}
