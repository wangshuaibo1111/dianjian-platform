package com.dianjian.agent.service;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.UpdateWrapper;
import com.dianjian.agent.entity.AgentRefund;
import com.dianjian.agent.exception.AgentApiException;
import com.dianjian.agent.mapper.AgentRefundMapper;
import com.dianjian.agent.support.OrderStatus;
import com.dianjian.agent.support.RefundEligibility;
import com.dianjian.entity.Voucher;
import com.dianjian.entity.VoucherOrder;
import com.dianjian.mapper.VoucherMapper;
import com.dianjian.mapper.VoucherOrderMapper;
import lombok.extern.slf4j.Slf4j;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * 退款/取消的事务服务。
 *
 * <p>单独一个 Bean 的原因与 {@code SeckillOrderTxService} 相同：
 * {@code @Transactional} 必须经过 Spring 代理才生效，同类内部自调用不会开事务。
 *
 * <p>并发控制策略（三层）：
 * <ol>
 *     <li>{@code SELECT ... FOR UPDATE} 锁住订单行，把「读状态→判资格→推状态」串行化；</li>
 *     <li>更新时再带一次状态条件（{@code WHERE status = 预期值}），防止绕过锁的写入；</li>
 *     <li>{@code uk_order_active(order_id, active_flag)} 唯一索引兜底，保证一单只有一个进行中退款。</li>
 * </ol>
 */
@Slf4j
@Service
public class AgentRefundTxService {

    private final AgentRefundMapper agentRefundMapper;
    private final VoucherOrderMapper voucherOrderMapper;
    private final VoucherMapper voucherMapper;
    private final RefundEligibility eligibility;

    public AgentRefundTxService(AgentRefundMapper agentRefundMapper,
                                VoucherOrderMapper voucherOrderMapper,
                                VoucherMapper voucherMapper,
                                RefundEligibility eligibility) {
        this.agentRefundMapper = agentRefundMapper;
        this.voucherOrderMapper = voucherOrderMapper;
        this.voucherMapper = voucherMapper;
        this.eligibility = eligibility;
    }

    /**
     * 受理退款：锁订单 → 校验归属与资格 → 建退款单 → 订单置为「退款中」。
     *
     * <p>注意这里只把订单推进到 REFUNDING，真正的资金动作要等支付通道回执
     * （演示环境由 {@link AgentRefundScheduler} 模拟）。
     */
    @Transactional(rollbackFor = Exception.class)
    public AgentRefund submitRefund(Long orderId, Long userId, String reasonCode,
                                    String reasonText, String idempotencyKey) {
        VoucherOrder order = lockAndCheckOwnership(orderId, userId);

        RefundEligibility.Verdict verdict = eligibility.evaluate(order, reasonCode);
        if (!verdict.isRefundable()) {
            throw AgentApiException.businessRuleViolation(verdict.getMessage());
        }

        Integer activeCount = agentRefundMapper.selectCount(new QueryWrapper<AgentRefund>()
                .eq("order_id", orderId)
                .eq("active_flag", 1));
        if (activeCount != null && activeCount > 0) {
            throw AgentApiException.orderStatusConflict("该订单已有进行中的退款");
        }

        AgentRefund refund = new AgentRefund()
                .setOrderId(orderId)
                .setUserId(userId)
                .setReasonCode(reasonCode)
                .setReasonText(reasonText)
                .setAmount(amountOf(order))
                .setStatus(AgentRefund.STATUS_REFUNDING)
                .setActiveFlag(1)
                .setIdempotencyKey(idempotencyKey);
        try {
            agentRefundMapper.insert(refund);
        } catch (DuplicateKeyException e) {
            // 唯一索引兜底：并发下另一个请求已经建了进行中的退款
            throw AgentApiException.orderStatusConflict("该订单已有进行中的退款");
        }

        updateOrderStatus(orderId, OrderStatus.PAID, OrderStatus.REFUNDING);
        return refund;
    }

    /** 取消订单：仅未支付可取消，直接置为已取消。 */
    @Transactional(rollbackFor = Exception.class)
    public VoucherOrder cancelOrder(Long orderId, Long userId) {
        VoucherOrder order = lockAndCheckOwnership(orderId, userId);
        if (order.getStatus() == null || order.getStatus() != OrderStatus.UNPAID) {
            throw AgentApiException.orderStatusConflict(
                    "只有未支付订单可以取消，当前状态：" + OrderStatus.name(order.getStatus()));
        }
        updateOrderStatus(orderId, OrderStatus.UNPAID, OrderStatus.CANCELLED);
        return order;
    }

    /**
     * 模拟支付通道回执：REFUNDING → REFUNDED，订单同步置为「已退款」。
     *
     * @return 是否真的完成了状态流转
     */
    @Transactional(rollbackFor = Exception.class)
    public boolean completeRefund(Long refundId) {
        AgentRefund refund = agentRefundMapper.selectById(refundId);
        if (refund == null || !AgentRefund.STATUS_REFUNDING.equals(refund.getStatus())) {
            return false;
        }
        // 先推进订单状态，它同时充当哨兵：订单不在「退款中」就说明状态异常，本次不动退款单
        int orderUpdated = voucherOrderMapper.update(null, new UpdateWrapper<VoucherOrder>()
                .eq("id", refund.getOrderId())
                .eq("status", OrderStatus.REFUNDING)
                .set("status", OrderStatus.REFUNDED)
                .set("refund_time", java.time.LocalDateTime.now()));
        if (orderUpdated != 1) {
            log.warn("退款完成失败：订单状态不是退款中 orderId={} refundId={}",
                    refund.getOrderId(), refundId);
            return false;
        }
        agentRefundMapper.update(null, new UpdateWrapper<AgentRefund>()
                .eq("id", refundId)
                .eq("status", AgentRefund.STATUS_REFUNDING)
                .set("status", AgentRefund.STATUS_REFUNDED)
                // 释放「进行中」占位，允许该订单未来再次发起退款（例如二次售后）
                .set("active_flag", null));
        log.info("退款完成 refundId={} orderId={}", refundId, refund.getOrderId());
        return true;
    }

    private VoucherOrder lockAndCheckOwnership(Long orderId, Long userId) {
        VoucherOrder order = agentRefundMapper.lockOrderForUpdate(orderId);
        if (order == null) {
            throw AgentApiException.orderNotFound();
        }
        if (!order.getUserId().equals(userId)) {
            // 越权：订单存在但不属于当前用户。不回 404，避免通过返回码探测订单是否存在归属他人
            throw AgentApiException.forbidden("该订单不属于当前用户");
        }
        return order;
    }

    /** 条件更新：只有当前状态等于预期值时才推进，防止绕过行锁的并发写入。 */
    private void updateOrderStatus(Long orderId, int expected, int target) {
        int updated = voucherOrderMapper.update(null, new UpdateWrapper<VoucherOrder>()
                .eq("id", orderId)
                .eq("status", expected)
                .set("status", target));
        if (updated != 1) {
            throw AgentApiException.orderStatusConflict("订单状态已变化，请刷新后重试");
        }
    }

    /** 退款金额取券的支付金额；券不存在时退 0，不阻断流程。 */
    private Long amountOf(VoucherOrder order) {
        Voucher voucher = voucherMapper.selectById(order.getVoucherId());
        if (voucher == null || voucher.getPayValue() == null) {
            return 0L;
        }
        return voucher.getPayValue();
    }
}
