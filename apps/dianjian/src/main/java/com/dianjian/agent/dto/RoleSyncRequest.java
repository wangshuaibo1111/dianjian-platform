package com.dianjian.agent.dto;

import lombok.Data;

/** Agent 管理员变更角色后同步到 Java 权威层的请求。 */
@Data
public class RoleSyncRequest {
    private String role;
}
