package com.dianjian.agent.support;

import com.dianjian.agent.config.AgentProperties;
import com.dianjian.entity.VoucherOrder;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;

/**
 * 退款资格判定。
 *
 * <p>查询接口（GET /orders/{id} 的 refundable 字段）和写接口（POST /refunds）
 * <b>共用同一个判定函数</b>。这一点很重要：如果两处各写一套规则，
 * 迟早会出现「按钮显示可退、点了却被拒」的矛盾，
 * 而这类矛盾在售后场景里会直接变成投诉。
 */
@Component
public class RefundEligibility {

    private final AgentProperties properties;

    public RefundEligibility(AgentProperties properties) {
        this.properties = properties;
    }

    /** 判定结果：能否退款 + 不能退时的机器可读原因 */
    public static class Verdict {
        private final boolean refundable;
        private final String reasonCode;
        private final String message;
        private final LocalDateTime deadline;

        Verdict(boolean refundable, String reasonCode, String message, LocalDateTime deadline) {
            this.refundable = refundable;
            this.reasonCode = reasonCode;
            this.message = message;
            this.deadline = deadline;
        }

        public boolean isRefundable() {
            return refundable;
        }

        public String getReasonCode() {
            return reasonCode;
        }

        public String getMessage() {
            return message;
        }

        public LocalDateTime getDeadline() {
            return deadline;
        }
    }

    /**
     * 列表/详情展示用判定：不假设申请类型。
     *
     * <p>已支付订单始终允许进入售后流程，因为质量问题不受 7 天无理由
     * 时限约束；用户选择「无理由退货」时，写接口会再按 7 天窗口拒绝。
     */
    public Verdict evaluate(VoucherOrder order) {
        return evaluate(order, null);
    }

    /**
     * 带申请类型的判定：只有无理由退货受 7 天窗口限制；
     * 质量问题及其他原因进入人工核验，不按 7 天自动拒绝。
     */
    public Verdict evaluate(VoucherOrder order, String reasonCode) {
        LocalDateTime deadline = deadlineOf(order);
        if (order == null || order.getStatus() == null) {
            return new Verdict(false, "ORDER_UNKNOWN", "订单状态未知", deadline);
        }
        switch (order.getStatus()) {
            case OrderStatus.UNPAID:
                return new Verdict(false, "ORDER_UNPAID", "订单尚未支付，无需退款", deadline);
            case OrderStatus.USED:
                return new Verdict(false, "ORDER_USED", "订单已核销，不支持退款", deadline);
            case OrderStatus.CANCELLED:
                return new Verdict(false, "ORDER_CANCELLED", "订单已取消", deadline);
            case OrderStatus.REFUNDING:
                return new Verdict(false, "REFUND_IN_PROGRESS", "该订单已有进行中的退款", deadline);
            case OrderStatus.REFUNDED:
                return new Verdict(false, "ALREADY_REFUNDED", "该订单已退款", deadline);
            case OrderStatus.PAID:
                boolean noReasonWindowExpired = deadline != null
                        && LocalDateTime.now().isAfter(deadline);
                if ("NO_REASON".equals(reasonCode) && noReasonWindowExpired) {
                    return new Verdict(false, "REFUND_WINDOW_EXPIRED",
                            "已超过 " + properties.getRefundWindowDays()
                                    + " 天无理由退货申请时效；如有质量问题，请按质量问题申请",
                            deadline);
                }
                return new Verdict(true, null, "可以申请退款", deadline);
            default:
                return new Verdict(false, "ORDER_UNKNOWN", "未知订单状态", deadline);
        }
    }

    /** 退款截止时间 = 支付时间（缺省用下单时间）+ 退款时效。 */
    public LocalDateTime deadlineOf(VoucherOrder order) {
        if (order == null) {
            return null;
        }
        LocalDateTime base = order.getPayTime() != null ? order.getPayTime() : order.getCreateTime();
        return base == null ? null : base.plusDays(properties.getRefundWindowDays());
    }
}
