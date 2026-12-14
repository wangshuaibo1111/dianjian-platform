package com.dianjian.config;

import com.dianjian.entity.SeckillVoucher;
import com.dianjian.service.ISeckillVoucherService;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.context.event.ApplicationReadyEvent;
import org.springframework.context.event.EventListener;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;

import javax.annotation.Resource;

import static com.dianjian.utils.RedisConstants.SECKILL_STOCK_KEY;

/**
 * 秒杀库存初始化。
 *
 * <p>课程 SQL 里的秒杀券是直接导入的，没有经过 {@code addSeckillVoucher}，
 * Redis 库存 key 可能不存在。缺少 key 时 Lua 会返回 -1，前台表现为
 * “活动未开始或库存未初始化”。应用启动后用 setIfAbsent 补齐，
 * 已有 key 不会被覆盖，避免重启把已扣减库存加回去。</p>
 */
@Slf4j
@Component
public class SeckillStockInitializer {

    @Resource
    private ISeckillVoucherService seckillVoucherService;

    @Resource
    private StringRedisTemplate stringRedisTemplate;

    @EventListener(ApplicationReadyEvent.class)
    public void initializeMissingStock() {
        int initialized = 0;
        for (SeckillVoucher voucher : seckillVoucherService.list()) {
            if (voucher.getVoucherId() == null || voucher.getStock() == null) {
                continue;
            }
            Boolean created = stringRedisTemplate.opsForValue().setIfAbsent(
                    SECKILL_STOCK_KEY + voucher.getVoucherId(),
                    String.valueOf(voucher.getStock())
            );
            if (Boolean.TRUE.equals(created)) {
                initialized++;
            }
        }
        if (initialized > 0) {
            log.info("initialized {} missing seckill stock keys", initialized);
        }
    }
}
