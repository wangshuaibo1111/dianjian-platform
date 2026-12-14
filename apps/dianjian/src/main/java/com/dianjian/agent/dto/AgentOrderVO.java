package com.dianjian.agent.dto;

import lombok.Data;

import java.time.LocalDateTime;

/**
 * 订单查询结果（GET /api/agent/orders/{orderId}）。
 *
 * <p>字段对齐 portfolio-docs/agent-api-contract.md §3.1，
 * 额外补充 {@code refundId}/{@code refundStatus} 让 Agent 不必再发一次请求。
 */
@Data
public class AgentOrderVO {

    private Long orderId;

    private Long userId;

    private Long voucherId;

    /** 券标题，供客服/客户展示，避免只显示 voucherId */
    private String voucherTitle;

    /** UNPAID / PAID / USED / CANCELLED / REFUNDING / REFUNDED */
    private String status;

    /** 金额（分） */
    private Long amount;

    private LocalDateTime createdAt;

    private LocalDateTime payTime;

    /** 当前是否可申请退款 */
    private Boolean refundable;

    /** 不可退款时的原因码，便于 Agent 向用户解释 */
    private String refundBlockedReason;

    /** 退款截止时间 = 支付时间 + 退款时效 */
    private LocalDateTime refundDeadline;

    /** 进行中的退款单号，没有则为 null */
    private Long refundId;

    private String refundStatus;
}
