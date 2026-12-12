package com.dianjian.agent.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;
import lombok.EqualsAndHashCode;
import lombok.experimental.Accessors;

import java.io.Serializable;
import java.time.LocalDate;
import java.time.LocalDateTime;

/**
 * 订单物流信息。
 *
 * <p>项目一原本只做券交易，没有物流概念；
 * 这里补一张最小表，作为 Agent 工具 {@code get_logistics} 的数据来源。
 */
@Data
@EqualsAndHashCode(callSuper = false)
@Accessors(chain = true)
@TableName("tb_order_logistics")
public class OrderLogistics implements Serializable {

    private static final long serialVersionUID = 1L;

    @TableId(value = "id", type = IdType.AUTO)
    private Long id;

    private Long orderId;

    private String carrier;

    private String trackingNo;

    /** CREATED / SHIPPED / IN_TRANSIT / DELIVERED */
    private String status;

    private LocalDate promisedDate;

    private LocalDateTime updatedAt;
}
