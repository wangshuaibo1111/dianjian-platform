package com.dianjian.agent.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;
import lombok.EqualsAndHashCode;
import lombok.experimental.Accessors;

import java.io.Serializable;
import java.time.LocalDateTime;

/**
 * Agent 操作审计日志。
 *
 * <p>记录「谁、何时、对哪个订单、做了什么、结果如何」，
 * 供事后追责与离线回放。只追加，不修改（业务层没有 update/delete 入口）。
 */
@Data
@EqualsAndHashCode(callSuper = false)
@Accessors(chain = true)
@TableName("tb_agent_audit_log")
public class AgentAuditLog implements Serializable {

    private static final long serialVersionUID = 1L;

    public static final String RESULT_SUCCESS = "SUCCESS";
    public static final String RESULT_REJECTED = "REJECTED";

    @TableId(value = "id", type = IdType.AUTO)
    private Long id;

    private String traceId;

    private Long userId;

    private Long orderId;

    private String action;

    private String params;

    private String result;

    private String detail;

    private LocalDateTime createdAt;
}
