package com.dianjian.seckill;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.dianjian.dto.Result;
import com.dianjian.dto.UserDTO;
import com.dianjian.entity.Voucher;
import com.dianjian.entity.VoucherOrder;
import com.dianjian.mapper.VoucherOrderMapper;
import com.dianjian.service.ISeckillVoucherService;
import com.dianjian.service.IVoucherOrderService;
import com.dianjian.service.IVoucherService;
import com.dianjian.service.impl.SeckillReconcileService;
import com.dianjian.utils.UserHolder;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.data.redis.connection.stream.PendingMessagesSummary;
import org.springframework.data.redis.core.StringRedisTemplate;

import javax.annotation.Resource;
import java.time.LocalDateTime;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicInteger;

import static com.dianjian.utils.RedisConstants.SECKILL_ORDER_KEY;
import static com.dianjian.utils.RedisConstants.SECKILL_STOCK_KEY;
import static com.dianjian.utils.RedisConstants.STREAM_ORDERS_GROUP;
import static com.dianjian.utils.RedisConstants.STREAM_ORDERS_KEY;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.junit.jupiter.api.Assertions.fail;

/**
 * 秒杀集成测试。
 *
 * <p>需要本地 MySQL/Redis（docker compose）和已执行的 migration：
 * <pre>
 * RUN_INTEGRATION_TESTS=true \
 * DB_URL='jdbc:mysql://127.0.0.1:3307/dianjian?useSSL=false&serverTimezone=UTC&allowPublicKeyRetrieval=true' \
 * DB_USERNAME=root DB_PASSWORD=root REDIS_HOST=127.0.0.1 REDIS_PORT=6379 \
 * conda run -n dianjian mvn -q -Dtest=SeckillConcurrencyTest test
 * </pre>
 */
@EnabledIfEnvironmentVariable(named = "RUN_INTEGRATION_TESTS", matches = "true")
@SpringBootTest
class SeckillConcurrencyTest {

    private static final int WAIT_SECONDS = 30;

    @Resource
    private IVoucherService voucherService;
    @Resource
    private ISeckillVoucherService seckillVoucherService;
    @Resource
    private IVoucherOrderService voucherOrderService;
    @Resource
    private VoucherOrderMapper voucherOrderMapper;
    @Resource
    private StringRedisTemplate stringRedisTemplate;
    @Resource
    private SeckillReconcileService seckillReconcileService;

    private Long voucherId;

    @AfterEach
    void cleanUp() throws InterruptedException {
        if (voucherId != null) {
            waitForNoPending();
            voucherOrderMapper.delete(new QueryWrapper<VoucherOrder>().eq("voucher_id", voucherId));
            seckillVoucherService.removeById(voucherId);
            voucherService.removeById(voucherId);
            stringRedisTemplate.delete(Arrays.asList(
                    SECKILL_STOCK_KEY + voucherId,
                    SECKILL_ORDER_KEY + voucherId));
        }
        UserHolder.removeUser();
    }

    @Test
    void seckillShouldNotOversell() throws Exception {
        long id = createVoucher(100);
        int success = runConcurrent(id, 500, null);

        awaitOrders(id, 100);
        List<VoucherOrder> orders = voucherOrderMapper.selectList(
                new QueryWrapper<VoucherOrder>().eq("voucher_id", id));
        long distinctUsers = orders.stream().map(VoucherOrder::getUserId).distinct().count();

        assertEquals(100, success, "500 并发、库存 100，应该只有 100 个请求拿到资格");
        assertEquals(100, orders.size(), "最终订单数应该是 100");
        assertEquals(100, distinctUsers, "100 个订单应该来自 100 个不同用户");
        assertEquals("0", stringRedisTemplate.opsForValue().get(SECKILL_STOCK_KEY + id));
        Integer dbStock = seckillVoucherService.getById(id).getStock();
        assertEquals(0, dbStock, "DB 最终库存应该是 0");
    }

    @Test
    void sameUserShouldOnlyCreateOneOrder() throws Exception {
        long id = createVoucher(100);
        long userId = 2_000_000L;
        int success = runConcurrent(id, 10, userId);

        awaitOrders(id, 1);
        List<VoucherOrder> orders = voucherOrderMapper.selectList(
                new QueryWrapper<VoucherOrder>().eq("voucher_id", id));

        assertEquals(1, success, "同一用户 10 并发，只应该有 1 次成功");
        assertEquals(1, orders.size(), "同一用户同一券只应该有 1 个订单");
        assertEquals("99", stringRedisTemplate.opsForValue().get(SECKILL_STOCK_KEY + id));
        assertEquals(99, seckillVoucherService.getById(id).getStock());
    }

    @Test
    void reconcileShouldRestoreMissingKeys() {
        long id = createVoucher(5);
        VoucherOrder order = new VoucherOrder();
        order.setId(System.currentTimeMillis());
        order.setUserId(3_000_000L);
        order.setVoucherId(id);
        voucherOrderMapper.insert(order);

        stringRedisTemplate.delete(Arrays.asList(
                SECKILL_STOCK_KEY + id,
                SECKILL_ORDER_KEY + id));
        seckillReconcileService.reconcile("test");

        assertEquals("5", stringRedisTemplate.opsForValue().get(SECKILL_STOCK_KEY + id));
        assertTrue(Boolean.TRUE.equals(stringRedisTemplate.opsForSet()
                .isMember(SECKILL_ORDER_KEY + id, String.valueOf(order.getUserId()))));
    }

    private long createVoucher(int stock) {
        Voucher voucher = new Voucher();
        voucher.setShopId(1L);
        voucher.setTitle("seckill-test-" + System.nanoTime());
        voucher.setSubTitle("test");
        voucher.setRules("test");
        voucher.setPayValue(100L);
        voucher.setActualValue(200L);
        voucher.setType(1);
        voucher.setStatus(1);
        voucher.setStock(stock);
        voucher.setBeginTime(LocalDateTime.now().minusMinutes(1));
        voucher.setEndTime(LocalDateTime.now().plusHours(1));
        voucherService.addSeckillVoucher(voucher);
        assertNotNull(voucher.getId(), "voucher id should be generated");
        this.voucherId = voucher.getId();
        return voucher.getId();
    }

    /**
     * @param fixedUserId 为 null 时每个线程使用不同 userId；否则所有线程使用同一个 userId
     */
    private int runConcurrent(long id, int threads, Long fixedUserId) throws InterruptedException {
        ExecutorService pool = Executors.newFixedThreadPool(threads);
        CountDownLatch ready = new CountDownLatch(threads);
        CountDownLatch start = new CountDownLatch(1);
        CountDownLatch done = new CountDownLatch(threads);
        AtomicInteger success = new AtomicInteger();
        AtomicInteger errors = new AtomicInteger();

        for (int i = 0; i < threads; i++) {
            final long userId = fixedUserId != null ? fixedUserId : 1_000_000L + i;
            pool.submit(() -> {
                UserDTO user = new UserDTO();
                user.setId(userId);
                UserHolder.saveUser(user);
                ready.countDown();
                try {
                    start.await();
                    Result result = voucherOrderService.seckillVoucher(id);
                    if (Boolean.TRUE.equals(result.getSuccess())) {
                        success.incrementAndGet();
                    }
                } catch (Exception e) {
                    errors.incrementAndGet();
                } finally {
                    UserHolder.removeUser();
                    done.countDown();
                }
            });
        }

        assertTrue(ready.await(10, TimeUnit.SECONDS), "线程未全部就绪");
        start.countDown();
        assertTrue(done.await(WAIT_SECONDS, TimeUnit.SECONDS), "并发请求未在超时时间内完成");
        pool.shutdownNow();
        assertEquals(0, errors.get(), "并发请求不应抛异常");
        return success.get();
    }

    private void awaitOrders(long id, int expected) throws InterruptedException {
        long deadline = System.currentTimeMillis() + WAIT_SECONDS * 1000L;
        Integer count = 0;
        while (System.currentTimeMillis() < deadline) {
            count = voucherOrderMapper.selectCount(
                    new QueryWrapper<VoucherOrder>().eq("voucher_id", id));
            if (count != null && count >= expected) {
                // 给消费者一点时间完成 XACK
                Thread.sleep(500);
                return;
            }
            Thread.sleep(100);
        }
        fail("等待订单超时，expected=" + expected + ", actual=" + count);
    }

    private void waitForNoPending() throws InterruptedException {
        long deadline = System.currentTimeMillis() + 10_000;
        while (System.currentTimeMillis() < deadline) {
            PendingMessagesSummary pending = stringRedisTemplate.opsForStream()
                    .pending(STREAM_ORDERS_KEY, STREAM_ORDERS_GROUP);
            if (pending == null || pending.getTotalPendingMessages() == 0) {
                return;
            }
            Thread.sleep(100);
        }
    }
}
