package com.dianjian.dto;

/**
 * 秒杀订单创建结果。
 */
public enum SeckillOrderCreateResult {

    /**
     * 创建成功。
     */
    SUCCESS,

    /**
     * 该用户已经买过这张券（幂等重复）。
     */
    DUPLICATE,

    /**
     * Redis 认为有库存，但 DB 条件扣减失败（库存已耗尽/不一致）。
     */
    NO_STOCK
}
