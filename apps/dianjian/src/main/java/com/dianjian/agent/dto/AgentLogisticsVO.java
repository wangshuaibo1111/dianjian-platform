package com.dianjian.agent.dto;

import lombok.Data;

import java.time.LocalDate;

/** 物流信息（GET /api/agent/orders/{orderId}/logistics）。 */
@Data
public class AgentLogisticsVO {

    private Long orderId;

    private String carrier;

    private String trackingNo;

    /** CREATED / SHIPPED / IN_TRANSIT / DELIVERED */
    private String status;

    private LocalDate promisedDate;
}
