package com.dianjian.agent.dto;

import lombok.Data;

/** Agent 消费 Java handoff ticket 的请求体。 */
@Data
public class HandoffConsumeRequest {
    private String ticket;
}
