package com.dianjian.service;

import com.dianjian.dto.Result;
import com.dianjian.entity.Shop;
import com.baomidou.mybatisplus.extension.service.IService;

/**
 * <p>
 *  服务类
 * </p>
 *
 * @author 虎哥
 * @since 2021-12-22
 */
public interface IShopService extends IService<Shop> {

    Result queryById(Long id);

    /** 按经纬度返回附近店铺（演示用，直接对 tb_shop 计算距离）。 */
    Result queryNearby(Double x, Double y, Integer limit);

    Result saveShop(Shop shop);

    Result update(Shop shop);

    Result queryShopByType(Integer typeId, Integer current, Double x, Double y);
}
