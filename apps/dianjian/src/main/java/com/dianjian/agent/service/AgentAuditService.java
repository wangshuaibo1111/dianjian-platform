package com.dianjian.agent.service;

import com.dianjian.agent.entity.AgentAuditLog;
import com.dianjian.agent.mapper.AgentAuditLogMapper;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;

/**
 * Agent 操作审计。
 *
 * <p>刻意做成 best-effort：审计写失败只记日志，不影响主流程。
 * 理由是被审计的操作（查订单、退款）本身更重要，
 * 不能因为日志库抖动就让用户退不了款；但失败必须留痕，便于事后补录。
 */
@Slf4j
@Service
public class AgentAuditService {

    private static final int PARAMS_MAX = 1000;
    private static final int DETAIL_MAX = 500;

    private final AgentAuditLogMapper auditLogMapper;

    public AgentAuditService(AgentAuditLogMapper auditLogMapper) {
        this.auditLogMapper = auditLogMapper;
    }

    public void success(String traceId, Long userId, Long orderId, String action, String params, String detail) {
        record(traceId, userId, orderId, action, params, AgentAuditLog.RESULT_SUCCESS, detail);
    }

    public void rejected(String traceId, Long userId, Long orderId, String action, String params, String detail) {
        record(traceId, userId, orderId, action, params, AgentAuditLog.RESULT_REJECTED, detail);
    }

    private void record(String traceId, Long userId, Long orderId, String action,
                        String params, String result, String detail) {
        try {
            auditLogMapper.insert(new AgentAuditLog()
                    .setTraceId(traceId)
                    .setUserId(userId)
                    .setOrderId(orderId)
                    .setAction(action)
                    .setParams(truncate(params, PARAMS_MAX))
                    .setResult(result)
                    .setDetail(truncate(detail, DETAIL_MAX))
                    .setCreatedAt(LocalDateTime.now()));
        } catch (Exception e) {
            log.error("agent 审计落库失败 action={} orderId={} traceId={}", action, orderId, traceId, e);
        }
    }

    private String truncate(String value, int max) {
        if (value == null) {
            return null;
        }
        return value.length() <= max ? value : value.substring(0, max);
    }
}
