package com.dianjian.agent.service;

import cn.hutool.core.util.StrUtil;
import cn.hutool.crypto.digest.DigestUtil;
import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.dianjian.agent.dto.AgentLogisticsVO;
import com.dianjian.agent.dto.AgentOrderVO;
import com.dianjian.agent.dto.AgentRefundVO;
import com.dianjian.agent.dto.CancelOrderRequest;
import com.dianjian.agent.dto.SubmitRefundRequest;
import com.dianjian.agent.entity.AgentIdempotencyRecord;
import com.dianjian.agent.entity.AgentRefund;
import com.dianjian.agent.entity.OrderLogistics;
import com.dianjian.agent.exception.AgentApiException;
import com.dianjian.agent.mapper.AgentRefundMapper;
import com.dianjian.agent.mapper.OrderLogisticsMapper;
import com.dianjian.agent.support.OrderStatus;
import com.dianjian.agent.support.RefundEligibility;
import com.dianjian.dto.UserDTO;
import com.dianjian.entity.Voucher;
import com.dianjian.entity.VoucherOrder;
import com.dianjian.mapper.VoucherMapper;
import com.dianjian.mapper.VoucherOrderMapper;
import com.dianjian.utils.UserHolder;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Agent 权威层的编排服务：把「参数校验 → 确认令牌 → 幂等 → 事务 → 审计」串成一条链路。
 *
 * <p>这里是<b>唯一</b>允许改动订单/退款状态的地方。
 * Agent（Python 侧）只能通过 HTTP 走到这里，不能直接读写数据库。
 */
@Slf4j
@Service
public class AgentOrderService {

    private static final List<String> REASON_CODES = Arrays.asList(
            "NO_REASON", "QUALITY_ISSUE", "WRONG_ITEM", "LOGISTICS_DAMAGE", "OTHER");

    private static final String ESTIMATED_ARRIVAL = "1-3 个工作日";

    private final VoucherOrderMapper voucherOrderMapper;
    private final VoucherMapper voucherMapper;
    private final AgentRefundMapper agentRefundMapper;
    private final OrderLogisticsMapper orderLogisticsMapper;
    private final AgentIdempotencyService idempotencyService;
    private final AgentAuditService auditService;
    private final ConfirmationTokenService confirmationTokenService;
    private final AgentRefundTxService refundTxService;
    private final RefundEligibility eligibility;
    private final ObjectMapper objectMapper;

    public AgentOrderService(VoucherOrderMapper voucherOrderMapper,
                             VoucherMapper voucherMapper,
                             AgentRefundMapper agentRefundMapper,
                             OrderLogisticsMapper orderLogisticsMapper,
                             AgentIdempotencyService idempotencyService,
                             AgentAuditService auditService,
                             ConfirmationTokenService confirmationTokenService,
                             AgentRefundTxService refundTxService,
                             RefundEligibility eligibility,
                             ObjectMapper objectMapper) {
        this.voucherOrderMapper = voucherOrderMapper;
        this.voucherMapper = voucherMapper;
        this.agentRefundMapper = agentRefundMapper;
        this.orderLogisticsMapper = orderLogisticsMapper;
        this.idempotencyService = idempotencyService;
        this.auditService = auditService;
        this.confirmationTokenService = confirmationTokenService;
        this.refundTxService = refundTxService;
        this.eligibility = eligibility;
        this.objectMapper = objectMapper;
    }

    // ------------------------------------------------------------------
    // 只读
    // ------------------------------------------------------------------

    public AgentOrderVO getOrder(Long orderId, String traceId) {
        Long userId = currentUserId();
        VoucherOrder order = voucherOrderMapper.selectById(orderId);
        if (order == null) {
            auditService.rejected(traceId, userId, orderId, "QUERY_ORDER", null, "订单不存在");
            throw AgentApiException.orderNotFound();
        }
        if (!order.getUserId().equals(userId)) {
            auditService.rejected(traceId, userId, orderId, "QUERY_ORDER", null, "订单不属于当前用户");
            throw AgentApiException.forbidden("该订单不属于当前用户");
        }

        AgentOrderVO vo = toOrderVO(order);

        auditService.success(traceId, userId, orderId, "QUERY_ORDER", null, "查询成功");
        return vo;
    }

    /**
     * 查询当前用户的订单列表（只读）。
     *
     * <p>统一门户和 Agent 的「我的订单」需要列表；仍由本权威层返回，
     * Agent 只做透传，不自行拼装订单状态。
     */
    public List<AgentOrderVO> listOrders(String traceId) {
        Long userId = currentUserId();
        List<VoucherOrder> orders = voucherOrderMapper.selectList(
                new QueryWrapper<VoucherOrder>()
                        .eq("user_id", userId)
                        .orderByDesc("create_time")
                        .last("limit 50"));
        List<AgentOrderVO> result = new java.util.ArrayList<>();
        for (VoucherOrder order : orders) {
            result.add(toOrderVO(order));
        }
        auditService.success(traceId, userId, null, "QUERY_ORDERS", null,
                "查询成功: " + result.size());
        return result;
    }

    private AgentOrderVO toOrderVO(VoucherOrder order) {
        RefundEligibility.Verdict verdict = eligibility.evaluate(order);
        AgentRefund active = findActiveRefund(order.getId());

        AgentOrderVO vo = new AgentOrderVO();
        vo.setOrderId(order.getId());
        vo.setUserId(order.getUserId());
        vo.setVoucherId(order.getVoucherId());
        Voucher voucher = voucherMapper.selectById(order.getVoucherId());
        vo.setVoucherTitle(voucher == null ? null : voucher.getTitle());
        vo.setStatus(OrderStatus.name(order.getStatus()));
        vo.setAmount(amountOfOrder(order));
        vo.setCreatedAt(order.getCreateTime());
        vo.setPayTime(order.getPayTime());
        vo.setRefundable(verdict.isRefundable());
        vo.setRefundBlockedReason(verdict.getReasonCode());
        vo.setRefundDeadline(verdict.getDeadline());
        if (active != null) {
            vo.setRefundId(active.getId());
            vo.setRefundStatus(active.getStatus());
        }
        return vo;
    }

    /** 查询当前用户的退款单列表（只读）。 */
    public List<AgentRefundVO> listRefunds(String traceId) {
        Long userId = currentUserId();
        List<AgentRefund> refunds = agentRefundMapper.selectList(
                new QueryWrapper<AgentRefund>()
                        .eq("user_id", userId)
                        .orderByDesc("created_at")
                        .last("limit 50"));
        List<AgentRefundVO> result = new java.util.ArrayList<>();
        for (AgentRefund refund : refunds) {
            result.add(toVO(refund, false));
        }
        auditService.success(traceId, userId, null, "QUERY_REFUNDS", null,
                "查询成功: " + result.size());
        return result;
    }

    public AgentRefundVO getRefund(Long refundId, String traceId) {
        Long userId = currentUserId();
        AgentRefund refund = agentRefundMapper.selectById(refundId);
        if (refund == null) {
            throw AgentApiException.refundNotFound();
        }
        if (!refund.getUserId().equals(userId)) {
            auditService.rejected(traceId, userId, refund.getOrderId(), "QUERY_REFUND", null, "退款单不属于当前用户");
            throw AgentApiException.forbidden("该退款单不属于当前用户");
        }
        return toVO(refund, false);
    }

    public AgentLogisticsVO getLogistics(Long orderId, String traceId) {
        Long userId = currentUserId();
        VoucherOrder order = voucherOrderMapper.selectById(orderId);
        if (order == null) {
            throw AgentApiException.orderNotFound();
        }
        if (!order.getUserId().equals(userId)) {
            throw AgentApiException.forbidden("该订单不属于当前用户");
        }
        OrderLogistics logistics = orderLogisticsMapper.selectOne(
                new QueryWrapper<OrderLogistics>().eq("order_id", orderId));
        if (logistics == null) {
            throw new AgentApiException(org.springframework.http.HttpStatus.NOT_FOUND,
                    "LOGISTICS_NOT_FOUND", "该订单暂无物流信息");
        }
        AgentLogisticsVO vo = new AgentLogisticsVO();
        vo.setOrderId(orderId);
        vo.setCarrier(logistics.getCarrier());
        vo.setTrackingNo(logistics.getTrackingNo());
        vo.setStatus(logistics.getStatus());
        vo.setPromisedDate(logistics.getPromisedDate());
        return vo;
    }

    // ------------------------------------------------------------------
    // 写操作
    // ------------------------------------------------------------------

    /**
     * 申请退款。顺序：参数校验 → HITL 确认 → 幂等抢占 → 事务落库 → 记录结果。
     *
     * <p>为什么不先查订单再校验确认令牌：两项都是无副作用的检查，
     * 放在幂等抢占之前，可以在参数不合法时干脆不写幂等表。
     */
    public Map<String, Object> submitRefund(SubmitRefundRequest request, String idempotencyKey, String traceId) {
        UserDTO user = currentUser();
        return submitRefundForUser(request, idempotencyKey, traceId, user.getId(), false);
    }

    /**
     * 服务端代执行退款：只依赖服务令牌 + 确认令牌，不要求客户 Authorization。
     *
     * <p>确认令牌由 Agent 在人工批准后签发，绑定 orderId 与 userId；
     * Java 从令牌中恢复用户身份，再走与用户直连完全相同的归属校验、
     * 幂等与状态机。这样客户退出登录不会让已批准的退款无法执行。
     */
    public Map<String, Object> submitRefundDelegated(SubmitRefundRequest request,
                                                     String idempotencyKey,
                                                     String traceId) {
        validateSubmitRefund(request);
        Long userId = confirmationTokenService.verifyAndGetUserId(
                request.getConfirmationToken(), request.getOrderId());
        return submitRefundForUser(request, idempotencyKey, traceId, userId, true);
    }

    private Map<String, Object> submitRefundForUser(SubmitRefundRequest request,
                                                    String idempotencyKey,
                                                    String traceId,
                                                    Long userId,
                                                    boolean confirmationVerified) {
        validateSubmitRefund(request);
        String key = requireIdempotencyKey(idempotencyKey);

        // HITL：确认标记与一次性令牌缺一不可，模型无法伪造签名
        if (!Boolean.TRUE.equals(request.getConfirmed())) {
            auditService.rejected(traceId, userId, request.getOrderId(),
                    "SUBMIT_REFUND", null, "缺少用户确认");
            throw AgentApiException.confirmationRequired("高风险操作需要用户明确确认");
        }
        if (!confirmationVerified) {
            confirmationTokenService.verify(request.getConfirmationToken(), request.getOrderId(), userId);
        }

        String hash = DigestUtil.sha256Hex(request.getOrderId() + "|"
                + request.getReasonCode() + "|" + StrUtil.nullToEmpty(request.getReasonText()));

        String replayed = idempotencyService.begin(
                AgentIdempotencyRecord.SCOPE_SUBMIT_REFUND, key, userId, hash);
        if (replayed != null) {
            Map<String, Object> body = readAsMap(replayed);
            // 首次响应是 Long，JSON 反序列化后小数字会变成 Integer；
            // 统一回 Long，保证重放响应与首次响应的类型一致。
            normalizeNumericFields(body, "refundId", "orderId", "amount");
            body.put("idempotentReplay", true);
            auditService.success(traceId, userId, request.getOrderId(),
                    "SUBMIT_REFUND", key, "幂等重放");
            return body;
        }

        try {
            AgentRefund refund = refundTxService.submitRefund(request.getOrderId(), userId,
                    request.getReasonCode(), request.getReasonText(), key);
            Map<String, Object> body = new LinkedHashMap<>();
            body.put("refundId", refund.getId());
            body.put("orderId", refund.getOrderId());
            body.put("status", refund.getStatus());
            body.put("amount", refund.getAmount());
            body.put("estimatedArrival", ESTIMATED_ARRIVAL);
            body.put("idempotentReplay", false);

            idempotencyService.complete(AgentIdempotencyRecord.SCOPE_SUBMIT_REFUND, key, toJson(body));
            auditService.success(traceId, userId, request.getOrderId(),
                    "SUBMIT_REFUND", key, "退款单 " + refund.getId() + " 已受理");
            return body;
        } catch (RuntimeException e) {
            idempotencyService.abort(AgentIdempotencyRecord.SCOPE_SUBMIT_REFUND, key);
            auditService.rejected(traceId, userId, request.getOrderId(),
                    "SUBMIT_REFUND", key, e.getMessage());
            throw e;
        }
    }

    /** 取消订单：仅未支付订单，同样需要确认令牌与幂等键。 */
    public Map<String, Object> cancelOrder(Long orderId, CancelOrderRequest request,
                                           String idempotencyKey, String traceId) {
        UserDTO user = currentUser();
        String key = requireIdempotencyKey(idempotencyKey);

        if (!Boolean.TRUE.equals(request.getConfirmed())) {
            auditService.rejected(traceId, user.getId(), orderId, "CANCEL_ORDER", null, "缺少用户确认");
            throw AgentApiException.confirmationRequired("取消订单需要用户明确确认");
        }
        confirmationTokenService.verify(request.getConfirmationToken(), orderId, user.getId());

        String hash = DigestUtil.sha256Hex(orderId + "|" + StrUtil.nullToEmpty(request.getReason()));

        String replayed = idempotencyService.begin(
                AgentIdempotencyRecord.SCOPE_CANCEL_ORDER, key, user.getId(), hash);
        if (replayed != null) {
            Map<String, Object> body = readAsMap(replayed);
            normalizeNumericFields(body, "orderId");
            body.put("idempotentReplay", true);
            return body;
        }

        try {
            refundTxService.cancelOrder(orderId, user.getId());
            Map<String, Object> body = new LinkedHashMap<>();
            body.put("orderId", orderId);
            body.put("status", OrderStatus.name(OrderStatus.CANCELLED));
            body.put("idempotentReplay", false);

            idempotencyService.complete(AgentIdempotencyRecord.SCOPE_CANCEL_ORDER, key, toJson(body));
            auditService.success(traceId, user.getId(), orderId, "CANCEL_ORDER", key, "订单已取消");
            return body;
        } catch (RuntimeException e) {
            idempotencyService.abort(AgentIdempotencyRecord.SCOPE_CANCEL_ORDER, key);
            auditService.rejected(traceId, user.getId(), orderId, "CANCEL_ORDER", key, e.getMessage());
            throw e;
        }
    }

    // ------------------------------------------------------------------
    // 内部工具
    // ------------------------------------------------------------------

    private void validateSubmitRefund(SubmitRefundRequest request) {
        if (request == null || request.getOrderId() == null) {
            throw AgentApiException.invalidParam("orderId 不能为空");
        }
        if (!REASON_CODES.contains(request.getReasonCode())) {
            throw AgentApiException.invalidParam("reasonCode 非法，可选值：" + REASON_CODES);
        }
        if (request.getReasonText() != null && request.getReasonText().length() > 255) {
            throw AgentApiException.invalidParam("reasonText 不能超过 255 个字符");
        }
    }

    private String requireIdempotencyKey(String key) {
        if (StrUtil.isBlank(key)) {
            throw AgentApiException.invalidParam("写操作必须携带 X-Idempotency-Key 请求头");
        }
        if (key.length() > 64) {
            throw AgentApiException.invalidParam("X-Idempotency-Key 不能超过 64 个字符");
        }
        return key;
    }

    private Long currentUserId() {
        return currentUser().getId();
    }

    private UserDTO currentUser() {
        UserDTO user = UserHolder.getUser();
        if (user == null) {
            throw AgentApiException.forbidden("未登录");
        }
        return user;
    }

    private AgentRefund findActiveRefund(Long orderId) {
        return agentRefundMapper.selectOne(new QueryWrapper<AgentRefund>()
                .eq("order_id", orderId)
                .eq("active_flag", 1)
                .last("limit 1"));
    }

    private Long amountOfOrder(VoucherOrder order) {
        if (order.getVoucherId() == null) {
            return null;
        }
        Voucher voucher = voucherMapper.selectById(order.getVoucherId());
        return voucher == null ? null : voucher.getPayValue();
    }

    private AgentRefundVO toVO(AgentRefund refund, boolean replayed) {
        AgentRefundVO vo = new AgentRefundVO();
        vo.setRefundId(refund.getId());
        vo.setOrderId(refund.getOrderId());
        vo.setUserId(refund.getUserId());
        vo.setStatus(refund.getStatus());
        vo.setAmount(refund.getAmount());
        vo.setReasonCode(refund.getReasonCode());
        vo.setCreatedAt(refund.getCreatedAt());
        vo.setRefundedAt(AgentRefund.STATUS_REFUNDED.equals(refund.getStatus()) ? refund.getUpdatedAt() : null);
        vo.setEstimatedArrival(ESTIMATED_ARRIVAL);
        vo.setIdempotentReplay(replayed);
        return vo;
    }

    private String toJson(Object value) {
        try {
            return objectMapper.writeValueAsString(value);
        } catch (Exception e) {
            throw new IllegalStateException("序列化幂等响应失败", e);
        }
    }

    @SuppressWarnings("unchecked")
    private Map<String, Object> readAsMap(String json) {
        try {
            return objectMapper.readValue(json, LinkedHashMap.class);
        } catch (Exception e) {
            throw new IllegalStateException("解析幂等响应失败", e);
        }
    }

    private void normalizeNumericFields(Map<String, Object> body, String... fields) {
        for (String field : fields) {
            Object value = body.get(field);
            if (value instanceof Number) {
                body.put(field, ((Number) value).longValue());
            }
        }
    }
}
