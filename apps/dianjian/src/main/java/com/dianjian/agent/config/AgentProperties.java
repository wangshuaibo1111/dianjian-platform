package com.dianjian.agent.config;

import lombok.Data;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

/**
 * Agent 权威层配置。
 *
 * <p>所有密钥都从环境变量注入，仓库里不出现真实值：
 * <pre>
 * AGENT_SERVICE_TOKEN  Agent 服务调用本服务时携带的服务令牌
 * AGENT_CONFIRM_SECRET 校验人工确认令牌（confirmationToken）的共享密钥
 * </pre>
 *
 * <p>两项缺失时应用仍可启动（不影响秒杀/缓存等既有功能），
 * 但 {@code /api/agent/**} 会 fail-closed 返回 503，避免「忘记配置 = 无鉴权」。
 */
@Slf4j
@Data
@Component
@ConfigurationProperties(prefix = "dianjian.agent")
public class AgentProperties {

    /** 服务间令牌，与用户登录态分离 */
    private String serviceToken;

    /** 人工确认令牌的 HMAC 密钥 */
    private String confirmSecret;

    /** 退款时效（天），自支付时间起算，默认 7 天（与项目三售后政策一致） */
    private long refundWindowDays = 7;

    /** 模拟支付通道回执的延迟（秒），默认 60 秒后由定时任务置为已退款 */
    private long refundCompleteDelaySeconds = 60;

    /** 定时任务扫描间隔（毫秒） */
    private long refundCompleteScanMs = 10000;

    public boolean isServiceTokenConfigured() {
        return serviceToken != null && !serviceToken.trim().isEmpty();
    }

    public boolean isConfirmSecretConfigured() {
        return confirmSecret != null && !confirmSecret.trim().isEmpty();
    }
}
