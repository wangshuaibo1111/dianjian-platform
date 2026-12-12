package com.dianjian.event;

import lombok.Getter;

/**
 * 商铺更新事件：在事务内发布，事务提交后删除缓存。
 */
@Getter
public class ShopUpdatedEvent {

    private final Long shopId;

    public ShopUpdatedEvent(Long shopId) {
        this.shopId = shopId;
    }
}
