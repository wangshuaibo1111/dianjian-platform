package com.dianjian.agent.dto;

import lombok.Data;

/**
 * 申请退款请求（POST /api/agent/refunds）。
 *
 * <p>{@code confirmed} 与 {@code confirmationToken} 是 HITL 的落点：
 * 用户在 Agent 界面确认后，Agent 才签发一次性令牌；服务端校验签名与过期时间，
 * 缺一不可。这样即使模型被提示词注入绕过，也拿不到合法的确认令牌。
 */
@Data
public class SubmitRefundRequest {

    private Long orderId;

    /** NO_REASON / QUALITY_ISSUE / WRONG_ITEM / LOGISTICS_DAMAGE / OTHER */
    private String reasonCode;

    private String reasonText;

    private Boolean confirmed;

    private String confirmationToken;
}
