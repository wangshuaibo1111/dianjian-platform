package com.dianjian.service.impl;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.dianjian.dto.SeckillOrderCreateResult;
import com.dianjian.entity.VoucherOrder;
import com.dianjian.mapper.VoucherOrderMapper;
import com.dianjian.service.ISeckillVoucherService;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * 秒杀订单事务服务。
 *
 * <p>为什么要单独一个 Bean：
 * <ul>
 *     <li>{@code @Transactional} 必须经过 Spring 代理，同类内部自调用不会开事务；</li>
 *     <li>扣库存和写订单必须在同一个事务里，避免“库存扣了、订单没写进去”；</li>
 *     <li>Redisson 锁留在事务外，避免事务持有 DB 连接时等待锁。</li>
 * </ul>
 */
@Service
public class SeckillOrderTxService {

    private final VoucherOrderMapper voucherOrderMapper;
    private final ISeckillVoucherService seckillVoucherService;

    public SeckillOrderTxService(VoucherOrderMapper voucherOrderMapper,
                                 ISeckillVoucherService seckillVoucherService) {
        this.voucherOrderMapper = voucherOrderMapper;
        this.seckillVoucherService = seckillVoucherService;
    }

    /**
     * 在一个事务里完成：查重 → 条件扣库存 → 写订单。
     *
     * <p>唯一索引冲突会抛 {@code DuplicateKeyException}，由调用方按幂等处理；
     * 其他异常会触发事务回滚，库存不会被扣掉。
     */
    @Transactional(rollbackFor = Exception.class)
    public SeckillOrderCreateResult create(VoucherOrder order) {
        Long userId = order.getUserId();
        Long voucherId = order.getVoucherId();

        Integer count = voucherOrderMapper.selectCount(new QueryWrapper<VoucherOrder>()
                .eq("user_id", userId)
                .eq("voucher_id", voucherId));
        if (count != null && count > 0) {
            return SeckillOrderCreateResult.DUPLICATE;
        }

        boolean stockDeducted = seckillVoucherService.update()
                .setSql("stock = stock - 1")
                .eq("voucher_id", voucherId)
                .gt("stock", 0)
                .update();
        if (!stockDeducted) {
            return SeckillOrderCreateResult.NO_STOCK;
        }

        int inserted = voucherOrderMapper.insert(order);
        if (inserted != 1) {
            throw new IllegalStateException("保存订单失败，orderId=" + order.getId());
        }
        return SeckillOrderCreateResult.SUCCESS;
    }
}
