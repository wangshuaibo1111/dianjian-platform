package com.dianjian.service.impl;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.dianjian.dto.Result;
import com.dianjian.dto.SeckillOrderCreateResult;
import com.dianjian.dto.UserDTO;
import com.dianjian.entity.SeckillVoucher;
import com.dianjian.entity.Voucher;
import com.dianjian.entity.VoucherOrder;
import com.dianjian.mapper.VoucherMapper;
import com.dianjian.mapper.VoucherOrderMapper;
import com.dianjian.service.ISeckillVoucherService;
import com.dianjian.service.IVoucherOrderService;
import com.dianjian.utils.RedisIdWorker;
import com.dianjian.utils.UserHolder;
import lombok.extern.slf4j.Slf4j;
import org.redisson.api.RLock;
import org.redisson.api.RedissonClient;
import org.springframework.core.io.ClassPathResource;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Service;

import javax.annotation.Resource;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

import static com.dianjian.utils.RedisConstants.SECKILL_STOCK_KEY;
import static com.dianjian.utils.RedisConstants.STREAM_ORDERS_KEY;

/**
 * <p>
 * 服务实现类
 * </p>
 *
 * @author 虎哥
 * @since 2021-12-22
 */
@Slf4j
@Service
public class VoucherOrderServiceImpl extends ServiceImpl<VoucherOrderMapper, VoucherOrder> implements IVoucherOrderService {

    @Resource
    private SeckillOrderTxService seckillOrderTxService;

    @Resource
    private RedisIdWorker redisIdWorker;
    @Resource
    private RedissonClient redissonClient;
    @Resource
    private StringRedisTemplate stringRedisTemplate;

    @Resource
    private VoucherMapper voucherMapper;
    @Resource
    private ISeckillVoucherService seckillVoucherService;

    private static final DefaultRedisScript<Long> SECKILL_SCRIPT;

    static {
        SECKILL_SCRIPT = new DefaultRedisScript<>();
        SECKILL_SCRIPT.setLocation(new ClassPathResource("seckill.lua"));
        SECKILL_SCRIPT.setResultType(Long.class);
    }


    /*private BlockingQueue<VoucherOrder> orderTasks = new ArrayBlockingQueue<>(1024 * 1024);
    private class VoucherOrderHandler implements Runnable{

        @Override
        public void run() {
            while (true){
                try {
                    // 1.获取队列中的订单信息
                    VoucherOrder voucherOrder = orderTasks.take();
                    // 2.创建订单
                    createVoucherOrder(voucherOrder);
                } catch (Exception e) {
                    log.error("处理订单异常", e);
                }
            }
        }
    }*/

    @Override
    public Result listMyOrders() {
        UserDTO user = UserHolder.getUser();
        if (user == null || user.getId() == null) {
            return Result.fail("请先登录");
        }
        List<VoucherOrder> orders = list(new QueryWrapper<VoucherOrder>()
                .eq("user_id", user.getId())
                .orderByDesc("create_time")
                .last("limit 50"));
        List<Map<String, Object>> result = new ArrayList<>();
        for (VoucherOrder order : orders) {
            Voucher voucher = voucherMapper.selectById(order.getVoucherId());
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("orderId", String.valueOf(order.getId()));
            item.put("voucherId", order.getVoucherId());
            item.put("title", voucher == null ? "代金券" : voucher.getTitle());
            item.put("payValue", voucher == null ? null : voucher.getPayValue());
            item.put("status", order.getStatus());
            item.put("createTime", order.getCreateTime());
            item.put("payTime", order.getPayTime());
            item.put("refundTime", order.getRefundTime());
            result.add(item);
        }
        return Result.ok(result);
    }

    @Override
    public Result payOrder(Long orderId) {
        UserDTO user = UserHolder.getUser();
        if (user == null || user.getId() == null) {
            return Result.fail("请先登录");
        }
        VoucherOrder order = getById(orderId);
        if (order == null) {
            return Result.fail("订单不存在");
        }
        if (!user.getId().equals(order.getUserId())) {
            return Result.fail("无权操作该订单");
        }
        if (order.getStatus() == null || order.getStatus() != 1) {
            return Result.fail("订单当前状态不允许支付");
        }
        order.setStatus(2);
        order.setPayTime(java.time.LocalDateTime.now());
        if (!updateById(order)) {
            return Result.fail("支付失败，请稍后重试");
        }
        return Result.ok(String.valueOf(orderId));
    }

    /**
     * Stream 消费者调用入口。
     *
     * <p>Redisson 锁在事务外；事务内只做“查重 + 扣库存 + 写订单”。
     *
     * @return true 表示可以 ACK（成功或幂等重复）；false 表示处理失败，消息应留在 pending 重试
     */
    boolean handleStreamOrder(VoucherOrder order) {
        Long userId = order.getUserId();
        Long voucherId = order.getVoucherId();
        RLock redisLock = redissonClient.getLock("lock:order:" + userId);
        boolean isLock = redisLock.tryLock();
        if (!isLock) {
            log.error("获取下单锁失败，userId={}, voucherId={}, orderId={}",
                    userId, voucherId, order.getId());
            return false;
        }

        try {
            SeckillOrderCreateResult result = seckillOrderTxService.create(order);
            switch (result) {
                case SUCCESS:
                    return true;
                case DUPLICATE:
                    log.warn("重复订单，userId={}, voucherId={}, orderId={}",
                            userId, voucherId, order.getId());
                    return true;
                case NO_STOCK:
                    // Redis 说还有库存、DB 已经没有：fail-closed，先把 Redis 库存置 0，防止继续超卖
                    stringRedisTemplate.opsForValue()
                            .set(SECKILL_STOCK_KEY + voucherId, "0");
                    log.error("DB 库存不足，Redis 库存已置 0，userId={}, voucherId={}, orderId={}",
                            userId, voucherId, order.getId());
                    throw new IllegalStateException("DB stock insufficient, orderId=" + order.getId());
                default:
                    return false;
            }
        } catch (DuplicateKeyException e) {
            if (e.getMessage() != null && e.getMessage().contains("uk_user_voucher")) {
                // 唯一索引最终防线：另一个线程/实例已经写入同一用户同一券的订单
                log.warn("唯一索引命中，按重复订单处理，userId={}, voucherId={}, orderId={}",
                        userId, voucherId, order.getId(), e);
                return true;
            }
            throw e;
        } finally {
            if (redisLock.isHeldByCurrentThread()) {
                redisLock.unlock();
            }
        }
    }

    @Override
    public Result seckillVoucher(Long voucherId) {
        // 活动时间必须先校验；Lua 只负责原子扣库存，不能替代业务时间判断。
        SeckillVoucher activity = seckillVoucherService.getById(voucherId);
        if (activity == null) {
            return Result.fail("秒杀活动不存在");
        }
        java.time.LocalDateTime now = java.time.LocalDateTime.now();
        if (activity.getBeginTime() != null && now.isBefore(activity.getBeginTime())) {
            return Result.fail("秒杀尚未开始");
        }
        if (activity.getEndTime() != null && now.isAfter(activity.getEndTime())) {
            return Result.fail("秒杀已经结束");
        }
        Long userId = UserHolder.getUser().getId();
        long orderId = redisIdWorker.nextId("order");
        // 1.执行lua脚本
        Long result = stringRedisTemplate.execute(
                SECKILL_SCRIPT,
                Collections.emptyList(),
                voucherId.toString(), userId.toString(), String.valueOf(orderId),
                STREAM_ORDERS_KEY
        );
        if (result == null) {
            log.error("秒杀 Lua 返回 null，voucherId={}, userId={}", voucherId, userId);
            return Result.fail("系统繁忙，请稍后重试");
        }
        int r = result.intValue();
        // 2.判断结果是否为0
        if (r == -1) {
            // 2.1.库存 key 缺失/未初始化：这是业务状态，不是服务器异常
            log.error("秒杀库存未初始化或活动未开始，voucherId={}, userId={}", voucherId, userId);
            return Result.fail("活动未开始或库存未初始化");
        }
        if (r != 0) {
            // 2.2.不为0，代表没有购买资格
            return Result.fail(r == 1 ? "库存不足" : "不能重复下单");
        }
        // 3.返回订单id（字符串避免超过 JS Number 安全整数范围）
        return Result.ok(String.valueOf(orderId));
    }

    /*@Override
    public Result seckillVoucher(Long voucherId) {
        Long userId = UserHolder.getUser().getId();
        // 1.执行lua脚本
        Long result = stringRedisTemplate.execute(
                SECKILL_SCRIPT,
                Collections.emptyList(),
                voucherId.toString(), userId.toString()
        );
        int r = result.intValue();
        // 2.判断结果是否为0
        if (r != 0) {
            // 2.1.不为0 ，代表没有购买资格
            return Result.fail(r == 1 ? "库存不足" : "不能重复下单");
        }
        // 2.2.为0 ，有购买资格，把下单信息保存到阻塞队列
        VoucherOrder voucherOrder = new VoucherOrder();
        // 2.3.订单id
        long orderId = redisIdWorker.nextId("order");
        voucherOrder.setId(orderId);
        // 2.4.用户id
        voucherOrder.setUserId(userId);
        // 2.5.代金券id
        voucherOrder.setVoucherId(voucherId);
        // 2.6.放入阻塞队列
        orderTasks.add(voucherOrder);

        // 3.返回订单id
        return Result.ok(orderId);
    }*/
    /*@Override
    public Result seckillVoucher(Long voucherId) {
        // 1.查询优惠券
        SeckillVoucher voucher = seckillVoucherService.getById(voucherId);
        // 2.判断秒杀是否开始
        if (voucher.getBeginTime().isAfter(LocalDateTime.now())) {
            // 尚未开始
            return Result.fail("秒杀尚未开始！");
        }
        // 3.判断秒杀是否已经结束
        if (voucher.getEndTime().isBefore(LocalDateTime.now())) {
            // 尚未开始
            return Result.fail("秒杀已经结束！");
        }
        // 4.判断库存是否充足
        if (voucher.getStock() < 1) {
            // 库存不足
            return Result.fail("库存不足！");
        }

        return createVoucherOrder(voucherId);
    }



    @Transactional
    public Result createVoucherOrder(Long voucherId) {
        // 5.一人一单
        Long userId = UserHolder.getUser().getId();

        // 创建锁对象
        RLock redisLock = redissonClient.getLock("lock:order:" + userId);
        // 尝试获取锁
        boolean isLock = redisLock.tryLock();
        // 判断
        if(!isLock){
            // 获取锁失败，直接返回失败或者重试
            return Result.fail("不允许重复下单！");
        }

        try {
            // 5.1.查询订单
            int count = query().eq("user_id", userId).eq("voucher_id", voucherId).count();
            // 5.2.判断是否存在
            if (count > 0) {
                // 用户已经购买过了
                return Result.fail("用户已经购买过一次！");
            }

            // 6.扣减库存
            boolean success = seckillVoucherService.update()
                    .setSql("stock = stock - 1") // set stock = stock - 1
                    .eq("voucher_id", voucherId).gt("stock", 0) // where id = ? and stock > 0
                    .update();
            if (!success) {
                // 扣减失败
                return Result.fail("库存不足！");
            }

            // 7.创建订单
            VoucherOrder voucherOrder = new VoucherOrder();
            // 7.1.订单id
            long orderId = redisIdWorker.nextId("order");
            voucherOrder.setId(orderId);
            // 7.2.用户id
            voucherOrder.setUserId(userId);
            // 7.3.代金券id
            voucherOrder.setVoucherId(voucherId);
            save(voucherOrder);

            // 7.返回订单id
            return Result.ok(orderId);
        } finally {
            // 释放锁
            redisLock.unlock();
        }

    }*/
    /*@Transactional
    public Result createVoucherOrder(Long voucherId) {
        // 5.一人一单
        Long userId = UserHolder.getUser().getId();

        // 创建锁对象
        SimpleRedisLock redisLock = new SimpleRedisLock("order:" + userId, stringRedisTemplate);
        // 尝试获取锁
        boolean isLock = redisLock.tryLock(1200);
        // 判断
        if(!isLock){
            // 获取锁失败，直接返回失败或者重试
            return Result.fail("不允许重复下单！");
        }

        try {
            // 5.1.查询订单
            int count = query().eq("user_id", userId).eq("voucher_id", voucherId).count();
            // 5.2.判断是否存在
            if (count > 0) {
                // 用户已经购买过了
                return Result.fail("用户已经购买过一次！");
            }

            // 6.扣减库存
            boolean success = seckillVoucherService.update()
                    .setSql("stock = stock - 1") // set stock = stock - 1
                    .eq("voucher_id", voucherId).gt("stock", 0) // where id = ? and stock > 0
                    .update();
            if (!success) {
                // 扣减失败
                return Result.fail("库存不足！");
            }

            // 7.创建订单
            VoucherOrder voucherOrder = new VoucherOrder();
            // 7.1.订单id
            long orderId = redisIdWorker.nextId("order");
            voucherOrder.setId(orderId);
            // 7.2.用户id
            voucherOrder.setUserId(userId);
            // 7.3.代金券id
            voucherOrder.setVoucherId(voucherId);
            save(voucherOrder);

            // 7.返回订单id
            return Result.ok(orderId);
        } finally {
            // 释放锁
            redisLock.unlock();
        }

    }*/

    /*@Transactional
    public Result createVoucherOrder(Long voucherId) {
        // 5.一人一单
        Long userId = UserHolder.getUser().getId();

        synchronized (userId.toString().intern()) {
            // 5.1.查询订单
            int count = query().eq("user_id", userId).eq("voucher_id", voucherId).count();
            // 5.2.判断是否存在
            if (count > 0) {
                // 用户已经购买过了
                return Result.fail("用户已经购买过一次！");
            }

            // 6.扣减库存
            boolean success = seckillVoucherService.update()
                    .setSql("stock = stock - 1") // set stock = stock - 1
                    .eq("voucher_id", voucherId).gt("stock", 0) // where id = ? and stock > 0
                    .update();
            if (!success) {
                // 扣减失败
                return Result.fail("库存不足！");
            }

            // 7.创建订单
            VoucherOrder voucherOrder = new VoucherOrder();
            // 7.1.订单id
            long orderId = redisIdWorker.nextId("order");
            voucherOrder.setId(orderId);
            // 7.2.用户id
            voucherOrder.setUserId(userId);
            // 7.3.代金券id
            voucherOrder.setVoucherId(voucherId);
            save(voucherOrder);

            // 7.返回订单id
            return Result.ok(orderId);
        }
    }*/
}
