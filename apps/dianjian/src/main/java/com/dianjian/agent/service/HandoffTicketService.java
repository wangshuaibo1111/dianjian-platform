package com.dianjian.agent.service;

import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Component;

import javax.annotation.Resource;
import java.util.Collections;
import java.util.UUID;
import java.util.concurrent.TimeUnit;

/**
 * 一次性 handoff ticket：Java 前台 → Agent 门户的免二次登录交接。
 *
 * <p>ticket 只放在 URL 里，Java token 存在 Redis，不进入浏览器地址栏/日志。
 * consume 使用 Lua 原子 GET+DEL，保证并发下也最多成功一次。
 */
@Component
public class HandoffTicketService {

    private static final String KEY_PREFIX = "agent:handoff:ticket:";
    private static final long TTL_SECONDS = 60;

    private static final DefaultRedisScript<String> CONSUME_SCRIPT =
            new DefaultRedisScript<>(
                    "local v = redis.call('GET', KEYS[1]); "
                            + "if v then redis.call('DEL', KEYS[1]) end; return v",
                    String.class);

    @Resource
    private StringRedisTemplate stringRedisTemplate;

    /** 签发 ticket；value 为 userId:javaToken，仅服务端可见。 */
    public String issue(Long userId, String javaToken) {
        if (userId == null || javaToken == null || javaToken.trim().isEmpty()) {
            throw new IllegalArgumentException("userId/javaToken 不能为空");
        }
        String ticket = UUID.randomUUID().toString().replace("-", "");
        stringRedisTemplate.opsForValue().set(
                KEY_PREFIX + ticket,
                userId + ":" + javaToken.trim(),
                TTL_SECONDS,
                TimeUnit.SECONDS);
        return ticket;
    }

    /** 原子消费 ticket；无效、过期或已使用返回 null。 */
    public HandoffTicket consume(String ticket) {
        if (!isValidTicket(ticket)) {
            return null;
        }
        String value = stringRedisTemplate.execute(
                CONSUME_SCRIPT,
                Collections.singletonList(KEY_PREFIX + ticket));
        if (value == null || value.isEmpty()) {
            return null;
        }
        int split = value.indexOf(':');
        if (split <= 0 || split == value.length() - 1) {
            return null;
        }
        try {
            return new HandoffTicket(
                    Long.parseLong(value.substring(0, split)),
                    value.substring(split + 1));
        } catch (NumberFormatException e) {
            return null;
        }
    }

    private boolean isValidTicket(String ticket) {
        return ticket != null
                && ticket.length() == 32
                && ticket.chars().allMatch(c ->
                        (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'));
    }

    public static final class HandoffTicket {
        private final Long userId;
        private final String javaToken;

        public HandoffTicket(Long userId, String javaToken) {
            this.userId = userId;
            this.javaToken = javaToken;
        }

        public Long getUserId() {
            return userId;
        }

        public String getJavaToken() {
            return javaToken;
        }
    }
}
