package com.dianjian.agent.dto;

import lombok.Data;

/** 取消订单请求（POST /api/agent/orders/{orderId}/cancel）。仅未支付订单可取消。 */
@Data
public class CancelOrderRequest {

    private String reason;

    private Boolean confirmed;

    private String confirmationToken;
}
