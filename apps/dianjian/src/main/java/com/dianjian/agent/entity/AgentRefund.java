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
 * Agent 退款单。
 *
 * <p>状态只有三个，比订单状态机简单：
 * <ul>
 *     <li>{@code REFUNDING}：已受理，等待支付通道回执；</li>
 *     <li>{@code REFUNDED}：退款完成，订单同步置为「已退款」；</li>
 *     <li>{@code REJECTED}：人工或规则拒绝。</li>
 * </ul>
 *
 * <p>{@code activeFlag} 为 1 表示「进行中」，结束时置 NULL。
 * 配合 {@code uk_order_active(order_id, active_flag)} 唯一索引，
 * 数据库层面保证同一订单同时只有一个进行中的退款。
 */
@Data
@EqualsAndHashCode(callSuper = false)
@Accessors(chain = true)
@TableName("tb_agent_refund")
public class AgentRefund implements Serializable {

    private static final long serialVersionUID = 1L;

    public static final String STATUS_REFUNDING = "REFUNDING";
    public static final String STATUS_REFUNDED = "REFUNDED";
    public static final String STATUS_REJECTED = "REJECTED";

    @TableId(value = "id", type = IdType.AUTO)
    private Long id;

    private Long orderId;

    private Long userId;

    private String reasonCode;

    private String reasonText;

    /** 退款金额，单位分 */
    private Long amount;

    private String status;

    /** 1 = 进行中；NULL = 已结束 */
    private Integer activeFlag;

    private String idempotencyKey;

    private LocalDateTime createdAt;

    private LocalDateTime updatedAt;
}
