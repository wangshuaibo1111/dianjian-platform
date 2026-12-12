package com.dianjian.agent.service;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.dianjian.agent.config.AgentProperties;
import com.dianjian.agent.entity.AgentRefund;
import com.dianjian.agent.mapper.AgentRefundMapper;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;
import java.util.List;

/**
 * 模拟支付通道回执。
 *
 * <p>真实系统里，退款提交后要等支付渠道异步回执才把「退款中」改为「已退款」。
 * 演示环境没有真实渠道，这里用一个定时任务代替：
 * 退款单创建满 {@code dianjian.agent.refund-complete-delay-seconds} 秒后自动完成。
 *
 * <p>这样一个「REFUNDING → REFUNDED」的状态机才是活的，
 * Agent 查询退款状态时能看到真实变化，而不是永远停在退款中。
 */
@Slf4j
@Component
public class AgentRefundScheduler {

    private final AgentRefundMapper agentRefundMapper;
    private final AgentRefundTxService refundTxService;
    private final AgentAuditService auditService;
    private final AgentProperties properties;

    public AgentRefundScheduler(AgentRefundMapper agentRefundMapper,
                                AgentRefundTxService refundTxService,
                                AgentAuditService auditService,
                                AgentProperties properties) {
        this.agentRefundMapper = agentRefundMapper;
        this.refundTxService = refundTxService;
        this.auditService = auditService;
        this.properties = properties;
    }

    @Scheduled(fixedDelayString = "${dianjian.agent.refund-complete-scan-ms:10000}")
    public void completeDueRefunds() {
        LocalDateTime before = LocalDateTime.now()
                .minusSeconds(properties.getRefundCompleteDelaySeconds());
        List<AgentRefund> dueList = agentRefundMapper.selectList(new QueryWrapper<AgentRefund>()
                .eq("status", AgentRefund.STATUS_REFUNDING)
                .le("created_at", before)
                .orderByAsc("id")
                .last("limit 50"));
        if (dueList.isEmpty()) {
            return;
        }
        for (AgentRefund refund : dueList) {
            try {
                if (refundTxService.completeRefund(refund.getId())) {
                    auditService.success(null, refund.getUserId(), refund.getOrderId(),
                            "REFUND_COMPLETED", null,
                            "退款单 " + refund.getId() + " 已由支付通道回执完成");
                }
            } catch (Exception e) {
                // 单条失败不影响其他退款，下一轮会重试
                log.error("完成退款失败 refundId={}", refund.getId(), e);
            }
        }
    }
}
