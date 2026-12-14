package com.dianjian.service;

import com.dianjian.dto.Result;
import com.dianjian.entity.VoucherOrder;
import com.baomidou.mybatisplus.extension.service.IService;

/**
 * <p>
 *  服务类
 * </p>
 *
 * @author 虎哥
 * @since 2021-12-22
 */
public interface IVoucherOrderService extends IService<VoucherOrder> {

    Result seckillVoucher(Long voucherId);

    /** 当前登录用户的订单列表（最小前端使用）。 */
    Result listMyOrders();

    /** 本地演示支付：把待支付订单标记为已支付。 */
    Result payOrder(Long orderId);
}
