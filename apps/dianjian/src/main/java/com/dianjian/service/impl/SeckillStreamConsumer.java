package com.dianjian.service.impl;

import cn.hutool.core.bean.BeanUtil;
import com.dianjian.entity.VoucherOrder;
import lombok.extern.slf4j.Slf4j;
import org.springframework.context.SmartLifecycle;
import org.springframework.data.redis.connection.stream.Consumer;
import org.springframework.data.redis.connection.stream.MapRecord;
import org.springframework.data.redis.connection.stream.ReadOffset;
import org.springframework.data.redis.connection.stream.RecordId;
import org.springframework.data.redis.connection.stream.StreamOffset;
import org.springframework.data.redis.connection.stream.StreamReadOptions;
import org.springframework.data.redis.core.RedisCallback;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;

import java.net.InetAddress;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

import static com.dianjian.utils.RedisConstants.STREAM_CONSUMER_PREFIX;
import static com.dianjian.utils.RedisConstants.STREAM_ORDER_MAX_RETRY;
import static com.dianjian.utils.RedisConstants.STREAM_ORDERS_DLQ;
import static com.dianjian.utils.RedisConstants.STREAM_ORDERS_GROUP;
import static com.dianjian.utils.RedisConstants.STREAM_ORDERS_KEY;

/**
 * 秒杀订单 Stream 消费者。
 *
 * <p>职责：
 * <ul>
 *     <li>启动时创建消费组（MKSTREAM，幂等处理 BUSYGROUP）；</li>
 *     <li>读取 stream.orders 的新消息并交给订单服务处理；</li>
 *     <li>处理 pending-list，失败重试，超过上限写死信队列；</li>
 *     <li>由 Spring 管理启动/停止，避免 @PostConstruct 非 daemon 线程挂起。</li>
 * </ul>
 */
@Slf4j
@Component
public class SeckillStreamConsumer implements SmartLifecycle {

    private final StringRedisTemplate stringRedisTemplate;
    private final VoucherOrderServiceImpl voucherOrderService;

    private final Map<String, Integer> retryCounts = new ConcurrentHashMap<>();

    private volatile boolean running = false;
    private Thread consumerThread;
    private String consumerName;

    public SeckillStreamConsumer(StringRedisTemplate stringRedisTemplate,
                                 VoucherOrderServiceImpl voucherOrderService) {
        this.stringRedisTemplate = stringRedisTemplate;
        this.voucherOrderService = voucherOrderService;
    }

    @Override
    public void start() {
        if (running) {
            return;
        }
        running = true;
        consumerName = buildConsumerName();
        ensureGroup();

        consumerThread = new Thread(this::consumeLoop, "seckill-stream-consumer");
        consumerThread.setDaemon(true);
        consumerThread.start();
        log.info("seckill stream consumer started, group={}, consumer={}",
                STREAM_ORDERS_GROUP, consumerName);
    }

    @Override
    public void stop() {
        running = false;
        Thread thread = consumerThread;
        if (thread != null) {
            thread.interrupt();
            try {
                thread.join(5000);
            } catch (InterruptedException e) {
                Thread.currentThread().interrupt();
            }
        }
        log.info("seckill stream consumer stopped, consumer={}", consumerName);
    }

    @Override
    public boolean isRunning() {
        return running;
    }

    @Override
    public int getPhase() {
        // 最后启动、最先停止，确保 Redis / 订单服务 Bean 已就绪
        return Integer.MAX_VALUE;
    }

    private void consumeLoop() {
        while (running) {
            try {
                List<MapRecord<String, Object, Object>> list = readNew();
                if (list == null || list.isEmpty()) {
                    // 没有新消息时顺便处理 pending，保证失败消息能被重试
                    handlePendingList();
                    continue;
                }

                boolean allProcessed = true;
                for (MapRecord<String, Object, Object> record : list) {
                    if (!process(record)) {
                        allProcessed = false;
                        break;
                    }
                }
                if (!allProcessed) {
                    sleep(500);
                    handlePendingList();
                }
            } catch (Exception e) {
                if (!running) {
                    break;
                }
                log.error("read seckill stream failed", e);
                if (containsMessage(e, "NOGROUP")) {
                    ensureGroup();
                }
                sleep(500);
                handlePendingList();
            }
        }
        log.info("seckill stream consumer loop exited");
    }

    private List<MapRecord<String, Object, Object>> readNew() {
        return stringRedisTemplate.opsForStream().read(
                Consumer.from(STREAM_ORDERS_GROUP, consumerName),
                StreamReadOptions.empty().count(1).block(Duration.ofSeconds(2)),
                StreamOffset.create(STREAM_ORDERS_KEY, ReadOffset.lastConsumed()));
    }

    private List<MapRecord<String, Object, Object>> readPending() {
        return stringRedisTemplate.opsForStream().read(
                Consumer.from(STREAM_ORDERS_GROUP, consumerName),
                StreamReadOptions.empty().count(1),
                StreamOffset.create(STREAM_ORDERS_KEY, ReadOffset.from("0")));
    }

    /**
     * 处理 pending-list。一次最多处理 100 条，避免异常时死循环。
     */
    private void handlePendingList() {
        int guard = 0;
        while (running && guard++ < 100) {
            List<MapRecord<String, Object, Object>> list;
            try {
                list = readPending();
            } catch (Exception e) {
                if (!running) {
                    return;
                }
                log.error("read seckill pending list failed", e);
                if (containsMessage(e, "NOGROUP")) {
                    ensureGroup();
                }
                return;
            }
            if (list == null || list.isEmpty()) {
                return;
            }
            for (MapRecord<String, Object, Object> record : list) {
                if (!process(record)) {
                    // 失败消息留在 pending，下一轮再重试
                    return;
                }
            }
        }
    }

    /**
     * @return true 表示消息已处理并 ACK（或已进死信并 ACK）；false 表示留在 pending 重试
     */
    private boolean process(MapRecord<String, Object, Object> record) {
        String recordId = record.getId().getValue();
        try {
            VoucherOrder order = BeanUtil.fillBeanWithMap(record.getValue(), new VoucherOrder(), true);
            if (!voucherOrderService.handleStreamOrder(order)) {
                throw new IllegalStateException("order not processed, userId=" + order.getUserId()
                        + ", voucherId=" + order.getVoucherId());
            }
            acknowledge(record.getId());
            retryCounts.remove(recordId);
            return true;
        } catch (Exception e) {
            int attempts = retryCounts.merge(recordId, 1, Integer::sum);
            if (attempts >= STREAM_ORDER_MAX_RETRY) {
                try {
                    deadLetter(record, e);
                } catch (Exception dlqError) {
                    log.error("write seckill dead letter failed, keep pending, recordId={}", recordId, dlqError);
                    return false;
                }
                acknowledge(record.getId());
                retryCounts.remove(recordId);
                log.error("seckill order moved to dead letter after {} attempts, recordId={}",
                        attempts, recordId, e);
                return true;
            }
            log.warn("seckill order failed ({}/{}), recordId={}", attempts, STREAM_ORDER_MAX_RETRY, recordId, e);
            return false;
        }
    }

    private void deadLetter(MapRecord<String, Object, Object> record, Exception e) {
        Map<String, String> payload = new HashMap<>();
        record.getValue().forEach((k, v) -> payload.put(String.valueOf(k), String.valueOf(v)));
        payload.put("originalRecordId", record.getId().getValue());
        payload.put("error", String.valueOf(e));
        payload.put("failedAt", String.valueOf(System.currentTimeMillis()));
        stringRedisTemplate.opsForStream().add(STREAM_ORDERS_DLQ, payload);
    }

    private void acknowledge(RecordId recordId) {
        stringRedisTemplate.opsForStream().acknowledge(STREAM_ORDERS_KEY, STREAM_ORDERS_GROUP, recordId);
    }

    private void ensureGroup() {
        try {
            stringRedisTemplate.execute((RedisCallback<String>) connection ->
                    connection.xGroupCreate(
                            STREAM_ORDERS_KEY.getBytes(StandardCharsets.UTF_8),
                            STREAM_ORDERS_GROUP,
                            ReadOffset.from("0"),
                            true));
            log.info("created stream group {} on {}", STREAM_ORDERS_GROUP, STREAM_ORDERS_KEY);
        } catch (Exception e) {
            if (containsMessage(e, "BUSYGROUP")) {
                log.debug("stream group {} already exists", STREAM_ORDERS_GROUP);
            } else {
                log.warn("create stream group failed, will retry on NOGROUP", e);
            }
        }
    }

    private String buildConsumerName() {
        String host = "unknown";
        try {
            host = InetAddress.getLocalHost().getHostName();
        } catch (Exception ignored) {
            // 保持稳定 consumer 名，便于重启后继续处理自己的 pending
        }
        // consumer 名只用 ASCII，避免中文主机名在 redis-cli / 监控里出现编码问题；
        // 加 host hash 防止不同主机清洗后重名。
        String safeHost = host.replaceAll("[^A-Za-z0-9._-]", "_");
        return STREAM_CONSUMER_PREFIX + "-" + safeHost + "-" + Integer.toHexString(host.hashCode());
    }

    private boolean containsMessage(Throwable throwable, String text) {
        Throwable current = throwable;
        while (current != null) {
            String message = current.getMessage();
            if (message != null && message.contains(text)) {
                return true;
            }
            current = current.getCause();
        }
        return false;
    }

    private void sleep(long millis) {
        try {
            Thread.sleep(millis);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }
}
