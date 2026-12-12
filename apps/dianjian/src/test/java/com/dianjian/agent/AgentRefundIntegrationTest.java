package com.dianjian.agent;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.dianjian.agent.dto.SubmitRefundRequest;
import com.dianjian.agent.entity.AgentAuditLog;
import com.dianjian.agent.entity.AgentIdempotencyRecord;
import com.dianjian.agent.entity.AgentRefund;
import com.dianjian.agent.exception.AgentApiException;
import com.dianjian.agent.mapper.AgentAuditLogMapper;
import com.dianjian.agent.mapper.AgentIdempotencyMapper;
import com.dianjian.agent.mapper.AgentRefundMapper;
import com.dianjian.agent.service.AgentOrderService;
import com.dianjian.agent.service.ConfirmationTokenService;
import com.dianjian.dto.UserDTO;
import com.dianjian.entity.VoucherOrder;
import com.dianjian.mapper.VoucherOrderMapper;
import com.dianjian.utils.UserHolder;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.boot.test.context.SpringBootTest;

import javax.annotation.Resource;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Agent 权威层集成测试。
 *
 * <p>需要本地 MySQL/Redis（docker compose）并且已执行 migration：
 * <pre>
 * mysql -uroot -p dianjian &lt; src/main/resources/db/migration/V20261207_01__add_agent_authority_layer.sql
 * RUN_INTEGRATION_TESTS=true AGENT_CONFIRM_SECRET=test-secret \
 * DB_URL='jdbc:mysql://127.0.0.1:3307/dianjian?useSSL=false&serverTimezone=UTC&allowPublicKeyRetrieval=true' \
 * DB_USERNAME=root DB_PASSWORD=root REDIS_HOST=127.0.0.1 REDIS_PORT=6379 \
 * mvn -q -Dtest=AgentRefundIntegrationTest test
 * </pre>
 */
@EnabledIfEnvironmentVariable(named = "RUN_INTEGRATION_TESTS", matches = "true")
@SpringBootTest
class AgentRefundIntegrationTest {

    private static final Long USER_ID = 990001L;
    private static final Long OTHER_USER_ID = 990002L;
    private static final long VOUCHER_ID = 1L;

    @Resource
    private AgentOrderService agentOrderService;
    @Resource
    private VoucherOrderMapper voucherOrderMapper;
    @Resource
    private AgentRefundMapper agentRefundMapper;
    @Resource
    private AgentIdempotencyMapper idempotencyMapper;
    @Resource
    private AgentAuditLogMapper auditLogMapper;
    @Resource
    private ConfirmationTokenService confirmationTokenService;

    private final List<Long> createdOrderIds = new ArrayList<>();

    @BeforeEach
    void setUp() {
        loginAs(USER_ID);
    }

    @AfterEach
    void tearDown() {
        for (Long orderId : createdOrderIds) {
            agentRefundMapper.delete(new QueryWrapper<AgentRefund>().eq("order_id", orderId));
            auditLogMapper.delete(new QueryWrapper<AgentAuditLog>().eq("order_id", orderId));
            voucherOrderMapper.deleteById(orderId);
        }
        createdOrderIds.clear();
        idempotencyMapper.delete(new QueryWrapper<AgentIdempotencyRecord>()
                .likeRight("idempotency_key", "it-"));
        UserHolder.removeUser();
    }

    @Test
    @DisplayName("同一个幂等键提交 10 次，只产生 1 条退款记录")
    void sameIdempotencyKeyCreatesOnlyOneRefund() {
        Long orderId = insertOrder(2, LocalDateTime.now().minusDays(1));
        String key = "it-" + UUID.randomUUID();

        Map<String, Object> first = agentOrderService.submitRefund(
                refundRequest(orderId), key, null);
        assertFalse((Boolean) first.get("idempotentReplay"));

        Map<String, Object> last = first;
        for (int i = 0; i < 9; i++) {
            last = agentOrderService.submitRefund(refundRequest(orderId), key, null);
        }

        assertTrue((Boolean) last.get("idempotentReplay"), "重复请求应标记为幂等重放");
        assertEquals(first.get("refundId"), last.get("refundId"), "重复请求必须返回同一个退款单");

        Integer count = agentRefundMapper.selectCount(
                new QueryWrapper<AgentRefund>().eq("order_id", orderId));
        assertEquals(1, count, "同一订单只应有一条退款记录");
    }

    @Test
    @DisplayName("同一幂等键对应不同请求体时返回 409 冲突")
    void sameKeyDifferentBodyConflicts() {
        Long orderId = insertOrder(2, LocalDateTime.now().minusDays(1));
        String key = "it-" + UUID.randomUUID();

        agentOrderService.submitRefund(refundRequest(orderId), key, null);

        SubmitRefundRequest another = refundRequest(orderId);
        another.setReasonCode("WRONG_ITEM");
        assertThrows(AgentApiException.class,
                () -> agentOrderService.submitRefund(another, key, null));
    }

    @Test
    @DisplayName("操作用户 A 的订单：用户 B 被拒绝且不产生退款")
    void otherUserCannotRefund() {
        Long orderId = insertOrder(2, LocalDateTime.now().minusDays(1));

        loginAs(OTHER_USER_ID);
        String token = confirmationTokenService.issue(orderId, OTHER_USER_ID, 300);

        AgentApiException e = assertThrows(AgentApiException.class, () ->
                agentOrderService.submitRefund(
                        refundRequest(orderId, token), "it-" + UUID.randomUUID(), null));
        assertEquals("FORBIDDEN", e.getCode());

        Integer count = agentRefundMapper.selectCount(
                new QueryWrapper<AgentRefund>().eq("order_id", orderId));
        assertEquals(0, count);
    }

    @Test
    @DisplayName("超过 7 天无理由退货窗口被拒绝")
    void expiredNoReasonWindowRejected() {
        Long orderId = insertOrder(2, LocalDateTime.now().minusDays(30));
        SubmitRefundRequest request = refundRequest(orderId);
        request.setReasonCode("NO_REASON");

        AgentApiException e = assertThrows(AgentApiException.class, () ->
                agentOrderService.submitRefund(
                        request, "it-" + UUID.randomUUID(), null));
        assertEquals("BUSINESS_RULE_VIOLATION", e.getCode());
        assertTrue(e.getMessage().contains("时效"));
    }

    @Test
    @DisplayName("质量问题超过 7 天仍可进入人工核验")
    void qualityIssueOutsideNoReasonWindowAllowed() {
        Long orderId = insertOrder(2, LocalDateTime.now().minusDays(30));

        Map<String, Object> result = agentOrderService.submitRefund(
                refundRequest(orderId), "it-" + UUID.randomUUID(), null);

        assertFalse((Boolean) result.get("idempotentReplay"));
        Integer count = agentRefundMapper.selectCount(
                new QueryWrapper<AgentRefund>().eq("order_id", orderId));
        assertEquals(1, count, "质量问题应创建退款单等待人工/支付通道处理");
    }

    @Test
    @DisplayName("客户退出登录后，服务端可用确认令牌代执行退款")
    void delegatedRefundWorksWithoutUserHolder() {
        Long orderId = insertOrder(2, LocalDateTime.now().minusDays(1));
        String token = confirmationTokenService.issue(orderId, USER_ID, 300);
        UserHolder.removeUser();

        Map<String, Object> result = agentOrderService.submitRefundDelegated(
                refundRequest(orderId, token), "it-" + UUID.randomUUID(), null);

        assertFalse((Boolean) result.get("idempotentReplay"));
        AgentRefund refund = agentRefundMapper.selectOne(
                new QueryWrapper<AgentRefund>().eq("order_id", orderId));
        assertEquals(USER_ID, refund.getUserId());
        assertEquals(AgentRefund.STATUS_REFUNDING, refund.getStatus());
    }

    @Test
    @DisplayName("缺少用户确认时被拒绝")
    void missingConfirmationRejected() {
        Long orderId = insertOrder(2, LocalDateTime.now().minusDays(1));
        SubmitRefundRequest request = refundRequest(orderId);
        request.setConfirmed(false);

        AgentApiException e = assertThrows(AgentApiException.class, () ->
                agentOrderService.submitRefund(request, "it-" + UUID.randomUUID(), null));
        assertEquals("CONFIRMATION_REQUIRED", e.getCode());
    }

    @Test
    @DisplayName("已核销订单不可退款")
    void usedOrderNotRefundable() {
        Long orderId = insertOrder(3, LocalDateTime.now().minusDays(1));

        AgentApiException e = assertThrows(AgentApiException.class, () ->
                agentOrderService.submitRefund(
                        refundRequest(orderId), "it-" + UUID.randomUUID(), null));
        assertEquals("BUSINESS_RULE_VIOLATION", e.getCode());
    }

    @Test
    @DisplayName("未支付订单可以取消，取消后状态变为已取消")
    void cancelUnpaidOrder() {
        Long orderId = insertOrder(1, null);
        String token = confirmationTokenService.issue(orderId, USER_ID, 300);

        agentOrderService.cancelOrder(orderId, cancelRequest(token), "it-" + UUID.randomUUID(), null);

        VoucherOrder order = voucherOrderMapper.selectById(orderId);
        assertEquals(4, order.getStatus());
    }

    @Test
    @DisplayName("已支付订单不能直接取消，需要走退款")
    void cancelPaidOrderRejected() {
        Long orderId = insertOrder(2, LocalDateTime.now().minusDays(1));
        String token = confirmationTokenService.issue(orderId, USER_ID, 300);

        AgentApiException e = assertThrows(AgentApiException.class, () ->
                agentOrderService.cancelOrder(orderId, cancelRequest(token),
                        "it-" + UUID.randomUUID(), null));
        assertEquals("ORDER_STATUS_CONFLICT", e.getCode());
    }

    // ------------------------------------------------------------------

    private Long insertOrder(int status, LocalDateTime payTime) {
        long orderId = 900000000000L + (System.nanoTime() % 100000000L);
        VoucherOrder order = new VoucherOrder()
                .setId(orderId)
                .setUserId(USER_ID)
                .setVoucherId(VOUCHER_ID)
                .setPayType(1)
                .setStatus(status)
                .setCreateTime(payTime == null ? LocalDateTime.now() : payTime)
                .setPayTime(payTime);
        voucherOrderMapper.insert(order);
        createdOrderIds.add(orderId);
        return orderId;
    }

    private SubmitRefundRequest refundRequest(Long orderId) {
        return refundRequest(orderId,
                confirmationTokenService.issue(orderId, USER_ID, 300));
    }

    private SubmitRefundRequest refundRequest(Long orderId, String token) {
        SubmitRefundRequest request = new SubmitRefundRequest();
        request.setOrderId(orderId);
        request.setReasonCode("QUALITY_ISSUE");
        request.setReasonText("收到时外包装破损");
        request.setConfirmed(true);
        request.setConfirmationToken(token);
        return request;
    }

    private com.dianjian.agent.dto.CancelOrderRequest cancelRequest(String token) {
        com.dianjian.agent.dto.CancelOrderRequest request = new com.dianjian.agent.dto.CancelOrderRequest();
        request.setReason("USER_CANCEL");
        request.setConfirmed(true);
        request.setConfirmationToken(token);
        return request;
    }

    private void loginAs(Long userId) {
        UserDTO user = new UserDTO();
        user.setId(userId);
        user.setNickName("agent-test-" + userId);
        UserHolder.saveUser(user);
    }
}
