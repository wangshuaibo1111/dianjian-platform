package com.dianjian.agent.service;

import cn.hutool.core.util.IdUtil;
import cn.hutool.core.util.StrUtil;
import com.dianjian.agent.config.AgentProperties;
import com.dianjian.agent.exception.AgentApiException;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Base64;

/**
 * 人工确认令牌（confirmationToken）的签发与校验。
 *
 * <p>令牌格式：{@code v1.<base64url(payload)>.<hexHmacSha256(payload)>}，
 * payload 为 {@code orderId:userId:expiresAtEpochSecond:nonce}。
 *
 * <p>为什么由 Agent 签发、Java 校验：
 * <ul>
 *     <li>「用户点确认」发生在 Agent 的界面上，只有它知道那一刻用户在确认什么；</li>
 *     <li>但令牌能否算数由 Java 决定——模型无法凭空造出一个签名正确的令牌，
 *         提示词注入最多骗到模型，骗不到 HMAC 密钥。</li>
 * </ul>
 *
 * <p>令牌绑定 orderId + userId，因此即使被重放到别的订单也会校验失败。
 */
@Slf4j
@Component
public class ConfirmationTokenService {

    private static final String PREFIX = "v1";
    private static final String HMAC_ALGORITHM = "HmacSHA256";

    private final AgentProperties properties;

    public ConfirmationTokenService(AgentProperties properties) {
        this.properties = properties;
    }

    /**
     * 签发确认令牌。
     *
     * @param ttlSeconds 有效期秒数，建议 5 分钟
     */
    public String issue(Long orderId, Long userId, long ttlSeconds) {
        requireConfigured();
        long expiresAt = System.currentTimeMillis() / 1000 + ttlSeconds;
        String payload = orderId + ":" + userId + ":" + expiresAt + ":" + IdUtil.fastSimpleUUID();
        String encoded = Base64.getUrlEncoder().withoutPadding()
                .encodeToString(payload.getBytes(StandardCharsets.UTF_8));
        return PREFIX + "." + encoded + "." + sign(encoded);
    }

    /**
     * 校验确认令牌：签名、过期时间、订单与用户绑定关系。
     * 任一不满足都会抛 {@link AgentApiException}，调用方无需再判断。
     */
    public void verify(String token, Long orderId, Long userId) {
        Long tokenUserId = verifyAndGetUserId(token, orderId);
        if (!tokenUserId.equals(userId)) {
            throw AgentApiException.confirmationRequired("人工确认令牌与当前订单或用户不匹配");
        }
    }

    /**
     * 校验并返回令牌中绑定的用户 ID。
     *
     * <p>供服务端代执行使用：请求没有用户 Authorization 时，Java 仍可从
     * Agent 签发的确认令牌中确认「这笔退款是哪个用户确认的」，再交给业务层
     * 做订单归属校验。令牌仍绑定 orderId，不能跨订单重放。
     */
    public Long verifyAndGetUserId(String token, Long orderId) {
        requireConfigured();
        if (StrUtil.isBlank(token)) {
            throw AgentApiException.confirmationRequired("高风险操作需要人工确认令牌");
        }
        String[] parts = token.split("\\.");
        if (parts.length != 3 || !PREFIX.equals(parts[0])) {
            throw AgentApiException.confirmationRequired("人工确认令牌格式非法");
        }
        String expected = sign(parts[1]);
        if (!MessageDigest.isEqual(expected.getBytes(StandardCharsets.UTF_8),
                parts[2].getBytes(StandardCharsets.UTF_8))) {
            throw AgentApiException.confirmationRequired("人工确认令牌签名无效");
        }
        String payload;
        try {
            payload = new String(Base64.getUrlDecoder().decode(parts[1]), StandardCharsets.UTF_8);
        } catch (IllegalArgumentException e) {
            throw AgentApiException.confirmationRequired("人工确认令牌格式非法");
        }
        String[] fields = payload.split(":");
        if (fields.length != 4) {
            throw AgentApiException.confirmationRequired("人工确认令牌内容非法");
        }
        long expiresAt;
        long tokenUserId;
        try {
            expiresAt = Long.parseLong(fields[2]);
            tokenUserId = Long.parseLong(fields[1]);
        } catch (NumberFormatException e) {
            throw AgentApiException.confirmationRequired("人工确认令牌内容非法");
        }
        if (System.currentTimeMillis() / 1000 > expiresAt) {
            throw AgentApiException.confirmationRequired("人工确认令牌已过期，请重新确认");
        }
        if (!fields[0].equals(String.valueOf(orderId))) {
            throw AgentApiException.confirmationRequired("人工确认令牌与当前订单不匹配");
        }
        return tokenUserId;
    }

    private String sign(String data) {
        try {
            Mac mac = Mac.getInstance(HMAC_ALGORITHM);
            mac.init(new SecretKeySpec(
                    properties.getConfirmSecret().getBytes(StandardCharsets.UTF_8), HMAC_ALGORITHM));
            byte[] digest = mac.doFinal(data.getBytes(StandardCharsets.UTF_8));
            StringBuilder sb = new StringBuilder(digest.length * 2);
            for (byte b : digest) {
                sb.append(Character.forDigit((b >> 4) & 0xF, 16));
                sb.append(Character.forDigit(b & 0xF, 16));
            }
            return sb.toString();
        } catch (Exception e) {
            throw new IllegalStateException("确认令牌签名失败", e);
        }
    }

    private void requireConfigured() {
        if (!properties.isConfirmSecretConfigured()) {
            throw AgentApiException.serviceNotConfigured();
        }
    }
}
