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
 * 写操作幂等记录。
 *
 * <p>唯一索引 {@code uk_key_scope(scope, idempotency_key)} 是幂等的最终防线：
 * 并发下两个相同 key 的请求只有一个能插入成功，另一个走「重放」分支。
 *
 * <p>{@code requestHash} 用于识别「同一个 key 但请求体不同」——
 * 这种调用是非法的（多半是客户端生成 key 有 bug），必须报 409 而不是静默返回旧结果。
 */
@Data
@EqualsAndHashCode(callSuper = false)
@Accessors(chain = true)
@TableName("tb_agent_idempotency")
public class AgentIdempotencyRecord implements Serializable {

    private static final long serialVersionUID = 1L;

    public static final String SCOPE_SUBMIT_REFUND = "SUBMIT_REFUND";
    public static final String SCOPE_CANCEL_ORDER = "CANCEL_ORDER";

    @TableId(value = "id", type = IdType.AUTO)
    private Long id;

    private String idempotencyKey;

    private String scope;

    private Long userId;

    private String requestHash;

    /** 首次执行的响应 JSON，重复请求原样返回 */
    private String responseJson;

    private LocalDateTime createdAt;
}
