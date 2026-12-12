package com.dianjian.service.impl;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.dianjian.entity.SeckillVoucher;
import com.dianjian.entity.VoucherOrder;
import com.dianjian.mapper.VoucherOrderMapper;
import com.dianjian.service.ISeckillVoucherService;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.util.StringUtils;

import java.time.LocalDateTime;
import java.util.List;
import java.util.stream.Collectors;

import static com.dianjian.utils.RedisConstants.SECKILL_ORDER_KEY;
import static com.dianjian.utils.RedisConstants.SECKILL_STOCK_KEY;

/**
 * 秒杀 Redis 状态对账。
 *
 * <p>启动时 + 定时扫描未结束的秒杀券：
 * <ul>
 *     <li>库存 key 缺失 → 用 DB 库存 SETNX 恢复；</li>
 *     <li>已购 Set 缺失 → 从 tb_voucher_order 重建；</li>
 *     <li>key 存在但不一致 → 只告警，不覆盖（避免把在途消息的扣减覆盖掉）。</li>
 * </ul>
 *
 * <p>注意：如果 Redis 丢了 key 但 Stream 里还有在途消息，按 DB 恢复可能高估库存；
 * 所以对账最好在低峰期执行，并配合 Redis AOF。
 */
@Slf4j
@Service
public class SeckillReconcileService implements ApplicationRunner {

    private static final int SADD_BATCH_SIZE = 500;

    private final ISeckillVoucherService seckillVoucherService;
    private final VoucherOrderMapper voucherOrderMapper;
    private final StringRedisTemplate stringRedisTemplate;

    public SeckillReconcileService(ISeckillVoucherService seckillVoucherService,
                                   VoucherOrderMapper voucherOrderMapper,
                                   StringRedisTemplate stringRedisTemplate) {
        this.seckillVoucherService = seckillVoucherService;
        this.voucherOrderMapper = voucherOrderMapper;
        this.stringRedisTemplate = stringRedisTemplate;
    }

    @Override
    public void run(ApplicationArguments args) {
        reconcile("startup");
    }

    @Scheduled(fixedDelayString = "${dianjian.seckill.reconcile-interval-ms:60000}",
            initialDelayString = "${dianjian.seckill.reconcile-interval-ms:60000}")
    public void scheduledReconcile() {
        reconcile("scheduled");
    }

    /**
     * 对账入口；定时任务和应用启动都会调用。
     *
     * <p>大白话：Redis 是门口的临时库存牌，MySQL 是账本。
     * 牌子丢了，就按账本补一块；牌子和账本对不上，就报警，不要直接改账本。
     */
    public void reconcile(String trigger) {
        List<SeckillVoucher> vouchers;
        try {
            vouchers = seckillVoucherService.query()
                    .gt("end_time", LocalDateTime.now())
                    .list();
        } catch (Exception e) {
            log.error("秒杀对账查询失败，trigger={}", trigger, e);
            return;
        }

        int restoredStock = 0;
        int rebuiltOrderSets = 0;
        for (SeckillVoucher voucher : vouchers) {
            try {
                if (reconcileStock(voucher)) {
                    restoredStock++;
                }
                if (reconcileOrderSet(voucher)) {
                    rebuiltOrderSets++;
                }
            } catch (Exception e) {
                log.error("秒杀对账失败，voucherId={}", voucher.getVoucherId(), e);
            }
        }
        log.info("秒杀对账完成，trigger={}, vouchers={}, restoredStock={}, rebuiltOrderSets={}",
                trigger, vouchers.size(), restoredStock, rebuiltOrderSets);
    }

    /**
     * @return true 表示本次恢复了库存 key
     */
    private boolean reconcileStock(SeckillVoucher voucher) {
        Long voucherId = voucher.getVoucherId();
        Integer dbStock = voucher.getStock();
        if (dbStock == null) {
            return false;
        }
        String stockKey = SECKILL_STOCK_KEY + voucherId;
        Boolean exists = stringRedisTemplate.hasKey(stockKey);
        if (!Boolean.TRUE.equals(exists)) {
            Boolean set = stringRedisTemplate.opsForValue()
                    .setIfAbsent(stockKey, String.valueOf(dbStock));
            if (Boolean.TRUE.equals(set)) {
                log.warn("秒杀库存 key 缺失，已按 DB 恢复，voucherId={}, stock={}", voucherId, dbStock);
                return true;
            }
            return false;
        }

        String redisStockStr = stringRedisTemplate.opsForValue().get(stockKey);
        if (!StringUtils.hasText(redisStockStr)) {
            log.error("秒杀库存 key 存在但值为空，voucherId={}", voucherId);
            return false;
        }
        try {
            int redisStock = Integer.parseInt(redisStockStr);
            if (redisStock > dbStock) {
                log.error("秒杀库存不一致（危险）：redisStock={} > dbStock={}，voucherId={}，请人工核查",
                        redisStock, dbStock, voucherId);
            } else if (redisStock < 0) {
                log.error("秒杀库存为负数：redisStock={}，voucherId={}，请人工核查",
                        redisStock, voucherId);
            }
        } catch (NumberFormatException e) {
            log.error("秒杀库存值不是数字：value={}，voucherId={}", redisStockStr, voucherId);
        }
        return false;
    }

    /**
     * @return true 表示本次重建了已购 Set
     */
    private boolean reconcileOrderSet(SeckillVoucher voucher) {
        Long voucherId = voucher.getVoucherId();
        String orderKey = SECKILL_ORDER_KEY + voucherId;
        Boolean exists = stringRedisTemplate.hasKey(orderKey);
        if (!Boolean.TRUE.equals(exists)) {
            int users = rebuildOrderSet(voucherId, orderKey);
            log.warn("秒杀已购 Set 缺失，已从 DB 重建，voucherId={}, users={}", voucherId, users);
            return true;
        }

        Long redisCount = stringRedisTemplate.opsForSet().size(orderKey);
        Integer dbCount = voucherOrderMapper.selectCount(
                new QueryWrapper<VoucherOrder>().eq("voucher_id", voucherId));
        if (redisCount != null && dbCount != null && redisCount < dbCount) {
            log.error("秒杀已购 Set 可能缺用户：redisCount={} < dbCount={}，voucherId={}，请人工核查",
                    redisCount, dbCount, voucherId);
        }
        return false;
    }

    private int rebuildOrderSet(Long voucherId, String orderKey) {
        List<VoucherOrder> orders = voucherOrderMapper.selectList(
                new QueryWrapper<VoucherOrder>()
                        .select("user_id")
                        .eq("voucher_id", voucherId));
        if (orders.isEmpty()) {
            return 0;
        }
        List<String> userIds = orders.stream()
                .map(VoucherOrder::getUserId)
                .filter(id -> id != null)
                .map(String::valueOf)
                .distinct()
                .collect(Collectors.toList());
        for (int i = 0; i < userIds.size(); i += SADD_BATCH_SIZE) {
            int end = Math.min(i + SADD_BATCH_SIZE, userIds.size());
            stringRedisTemplate.opsForSet()
                    .add(orderKey, userIds.subList(i, end).toArray(new String[0]));
        }
        return userIds.size();
    }
}
