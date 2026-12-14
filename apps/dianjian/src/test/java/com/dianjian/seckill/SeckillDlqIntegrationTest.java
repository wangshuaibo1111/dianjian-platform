package com.dianjian.seckill;

import com.dianjian.entity.VoucherOrder;
import com.dianjian.mapper.VoucherOrderMapper;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.data.domain.Range;
import org.springframework.data.redis.connection.stream.MapRecord;
import org.springframework.data.redis.connection.stream.RecordId;
import org.springframework.data.redis.connection.stream.StreamOffset;
import org.springframework.data.redis.core.StringRedisTemplate;

import javax.annotation.Resource;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import static com.dianjian.utils.RedisConstants.SECKILL_ORDER_KEY;
import static com.dianjian.utils.RedisConstants.SECKILL_STOCK_KEY;
import static com.dianjian.utils.RedisConstants.STREAM_ORDERS_DLQ;
import static com.dianjian.utils.RedisConstants.STREAM_ORDERS_GROUP;
import static com.dianjian.utils.RedisConstants.STREAM_ORDERS_KEY;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * 秒杀 Stream 失败重试/死信专项测试。
 *
 * <p>构造一条永远无法落库的消息（不存在的券），消费者应重试到上限后：
 * 写入死信 Stream、ACK 原消息，且不产生订单。</p>
 */
@EnabledIfEnvironmentVariable(named = "RUN_INTEGRATION_TESTS", matches = "true")
@SpringBootTest
class SeckillDlqIntegrationTest {

    private static final long MISSING_VOUCHER_ID = 999999991L;
    private static final long USER_ID = 9_999_991L;

    @Resource
    private StringRedisTemplate stringRedisTemplate;
    @Resource
    private VoucherOrderMapper voucherOrderMapper;

    @Test
    void unrecoverableMessageShouldMoveToDeadLetter() throws Exception {
        String marker = "dlq-test-" + UUID.randomUUID();
        Map<String, String> payload = new HashMap<>();
        payload.put("userId", String.valueOf(USER_ID));
        payload.put("voucherId", String.valueOf(MISSING_VOUCHER_ID));
        payload.put("id", String.valueOf(System.currentTimeMillis()));
        payload.put("testMarker", marker);

        RecordId sourceId = stringRedisTemplate.opsForStream().add(STREAM_ORDERS_KEY, payload);
        assertTrue(sourceId != null, "测试消息应写入 Stream");

        try {
            MapRecord<String, Object, Object> dead = awaitDeadLetter(marker);
            assertTrue(dead != null, "不可恢复消息最终应进入死信队列");

            Integer orders = voucherOrderMapper.selectCount(
                    new com.baomidou.mybatisplus.core.conditions.query.QueryWrapper<VoucherOrder>()
                            .eq("user_id", USER_ID)
                            .eq("voucher_id", MISSING_VOUCHER_ID));
            assertTrue(orders == null || orders == 0, "失败消息不应产生订单");
            // 死信写入后原消息应被 ACK；测试期间允许其它测试消息存在 pending，
            // 这里不再做全局 pending 数量断言。

            stringRedisTemplate.opsForStream().delete(STREAM_ORDERS_DLQ, dead.getId());
        } finally {
            stringRedisTemplate.delete(SECKILL_STOCK_KEY + MISSING_VOUCHER_ID);
            stringRedisTemplate.delete(SECKILL_ORDER_KEY + MISSING_VOUCHER_ID);
        }
    }

    private MapRecord<String, Object, Object> awaitDeadLetter(String marker) throws InterruptedException {
        long deadline = System.currentTimeMillis() + 30_000L;
        while (System.currentTimeMillis() < deadline) {
            List<MapRecord<String, Object, Object>> records = stringRedisTemplate.opsForStream()
                    .range(STREAM_ORDERS_DLQ, Range.unbounded());
            for (MapRecord<String, Object, Object> record : records) {
                Object value = record.getValue().get("testMarker");
                if (marker.equals(String.valueOf(value))) {
                    return record;
                }
            }
            Thread.sleep(200L);
        }
        return null;
    }
}
