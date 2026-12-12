package com.dianjian.agent.dto;

import lombok.Data;

import java.time.LocalDateTime;

/** 退款单（GET /api/agent/refunds/{refundId} 与写接口的返回体）。 */
@Data
public class AgentRefundVO {

    private Long refundId;

    private Long orderId;

    private Long userId;

    /** REFUNDING / REFUNDED / REJECTED */
    private String status;

    private Long amount;

    private String reasonCode;

    private LocalDateTime createdAt;

    private LocalDateTime refundedAt;

    /** 预计到账说明，仅演示用 */
    private String estimatedArrival;

    /** 本次是否为幂等重放（同 key 重复请求） */
    private Boolean idempotentReplay;
}
