package com.dianjian.agent;

import com.dianjian.agent.config.AgentProperties;
import com.dianjian.agent.exception.AgentApiException;
import com.dianjian.agent.service.ConfirmationTokenService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertDoesNotThrow;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

/**
 * 人工确认令牌的单元测试。
 *
 * <p>不依赖 Spring / MySQL / Redis，随时可跑：
 * <pre>
 * mvn -q -Dtest=ConfirmationTokenServiceTest test
 * </pre>
 */
class ConfirmationTokenServiceTest {

    private ConfirmationTokenService service;

    @BeforeEach
    void setUp() {
        service = new ConfirmationTokenService(props("test-confirm-secret"));
    }

    @Test
    @DisplayName("合法令牌可以通过校验")
    void validTokenPasses() {
        String token = service.issue(1001L, 2002L, 300);
        assertDoesNotThrow(() -> service.verify(token, 1001L, 2002L));
    }

    @Test
    @DisplayName("代执行模式可以从令牌恢复用户 ID")
    void verifyAndGetUserIdReturnsBoundUser() {
        String token = service.issue(1001L, 2002L, 300);
        assertEquals(2002L, service.verifyAndGetUserId(token, 1001L));
    }

    @Test
    @DisplayName("令牌绑定订单号：换一个订单就失效")
    void tokenBoundToOrder() {
        String token = service.issue(1001L, 2002L, 300);
        AgentApiException e = assertThrows(AgentApiException.class,
                () -> service.verify(token, 9999L, 2002L));
        assertEquals("CONFIRMATION_REQUIRED", e.getCode());
    }

    @Test
    @DisplayName("令牌绑定用户：越权用户拿着他人令牌也无法通过")
    void tokenBoundToUser() {
        String token = service.issue(1001L, 2002L, 300);
        AgentApiException e = assertThrows(AgentApiException.class,
                () -> service.verify(token, 1001L, 9999L));
        assertEquals("CONFIRMATION_REQUIRED", e.getCode());
    }

    @Test
    @DisplayName("篡改签名会被拒绝")
    void tamperedSignatureRejected() {
        String token = service.issue(1001L, 2002L, 300);
        String tampered = token.substring(0, token.length() - 4) + "ffff";
        assertThrows(AgentApiException.class, () -> service.verify(tampered, 1001L, 2002L));
    }

    @Test
    @DisplayName("过期令牌会被拒绝")
    void expiredTokenRejected() {
        String token = service.issue(1001L, 2002L, -1L);
        assertThrows(AgentApiException.class, () -> service.verify(token, 1001L, 2002L));
    }

    @Test
    @DisplayName("空令牌会被拒绝")
    void blankTokenRejected() {
        assertThrows(AgentApiException.class, () -> service.verify(null, 1001L, 2002L));
        assertThrows(AgentApiException.class, () -> service.verify("  ", 1001L, 2002L));
    }

    @Test
    @DisplayName("用别的密钥签发的令牌不能通过")
    void tokenFromOtherSecretRejected() {
        ConfirmationTokenService another = new ConfirmationTokenService(props("another-secret"));
        String token = another.issue(1001L, 2002L, 300);
        assertThrows(AgentApiException.class, () -> service.verify(token, 1001L, 2002L));
    }

    @Test
    @DisplayName("未配置密钥时拒绝签发")
    void unconfiguredSecretRejects() {
        ConfirmationTokenService unconfigured = new ConfirmationTokenService(new AgentProperties());
        assertThrows(AgentApiException.class, () -> unconfigured.issue(1001L, 2002L, 300));
    }

    @Test
    @DisplayName("兼容 Python Agent 签发的确认令牌（跨语言测试向量）")
    void verifiesPythonIssuedVector() {
        // 与 dianjian-agent/test_java_client.py 共用同一向量：
        // secret=test-confirm-secret, order=1001, user=2002,
        // expiresAt=4102444800, nonce=abcdef1234567890abcdef1234567890
        String token = "v1.MTAwMToyMDAyOjQxMDI0NDQ4MDA6YWJjZGVmMTIzNDU2Nzg5MGFi"
                + "Y2RlZjEyMzQ1Njc4OTA."
                + "40729d62faf04ed4cf9c89a1af9960621924c7149e97e620d91e2b96287d2576";
        assertDoesNotThrow(() -> service.verify(token, 1001L, 2002L));
    }

    private AgentProperties props(String secret) {
        AgentProperties properties = new AgentProperties();
        properties.setConfirmSecret(secret);
        properties.setServiceToken("test-service-token");
        return properties;
    }
}
