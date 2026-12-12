package com.dianjian.agent.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.dianjian.agent.entity.AgentRefund;
import com.dianjian.entity.VoucherOrder;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

/**
 * Agent 退款单 Mapper。
 *
 * <p>额外提供行锁查询：退款/取消必须先锁住订单行，
 * 保证「读状态 → 判断资格 → 推进状态」在并发下是串行的。
 * 锁在事务内由 {@code AgentRefundTxService} 加，事务结束自动释放。
 */
public interface AgentRefundMapper extends BaseMapper<AgentRefund> {

    @Select("SELECT * FROM tb_voucher_order WHERE id = #{orderId} FOR UPDATE")
    VoucherOrder lockOrderForUpdate(@Param("orderId") Long orderId);
}
