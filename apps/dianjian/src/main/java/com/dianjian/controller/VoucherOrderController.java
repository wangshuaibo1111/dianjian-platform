package com.dianjian.controller;


import com.dianjian.dto.Result;
import com.dianjian.service.IVoucherOrderService;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;

import org.springframework.web.bind.annotation.RestController;

import javax.annotation.Resource;

/**
 * <p>
 *  前端控制器
 * </p>
 *
 * @author 虎哥
 */
@RestController
@RequestMapping("/voucher-order")
public class VoucherOrderController {

    @Resource
    private IVoucherOrderService voucherOrderService;

    @PostMapping("seckill/{id}")
    public Result seckillVoucher(@PathVariable("id") Long voucherId) {
        return voucherOrderService.seckillVoucher(voucherId);
    }

    /** 当前登录用户的订单列表；由 LoginInterceptor 保证必须登录。 */
    @GetMapping("list")
    public Result listMyOrders() {
        return voucherOrderService.listMyOrders();
    }

    /** 本地演示支付：真实项目应接入支付回调，这里只用于走通售后流程。 */
    @PostMapping("pay/{id}")
    public Result payOrder(@PathVariable("id") Long orderId) {
        return voucherOrderService.payOrder(orderId);
    }
}
