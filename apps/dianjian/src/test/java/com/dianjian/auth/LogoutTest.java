package com.dianjian.auth;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.test.web.servlet.MockMvc;

import java.util.concurrent.TimeUnit;

import static com.dianjian.utils.RedisConstants.LOGIN_USER_KEY;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

/**
 * logout 集成测试。
 *
 * <p>需要本地 MySQL/Redis：
 * <pre>
 * RUN_INTEGRATION_TESTS=true \
 * DB_URL='jdbc:mysql://127.0.0.1:3307/dianjian?useSSL=false&serverTimezone=UTC&allowPublicKeyRetrieval=true' \
 * DB_USERNAME=root DB_PASSWORD=root REDIS_HOST=127.0.0.1 REDIS_PORT=6379 \
 * mvn -q -Dtest=LogoutTest test
 * </pre>
 */
@EnabledIfEnvironmentVariable(named = "RUN_INTEGRATION_TESTS", matches = "true")
@SpringBootTest
@AutoConfigureMockMvc
class LogoutTest {

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private StringRedisTemplate stringRedisTemplate;

    @Test
    void logoutShouldInvalidateToken() throws Exception {
        String token = "logout-test-" + System.nanoTime();
        String key = LOGIN_USER_KEY + token;

        stringRedisTemplate.opsForHash().put(key, "id", "1");
        stringRedisTemplate.opsForHash().put(key, "nickName", "logout-test");
        stringRedisTemplate.opsForHash().put(key, "icon", "");
        stringRedisTemplate.expire(key, 5, TimeUnit.MINUTES);

        try {
            mockMvc.perform(get("/user/me").header("authorization", token))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.success").value(true));

            mockMvc.perform(post("/user/logout").header("authorization", token))
                    .andExpect(status().isOk())
                    .andExpect(jsonPath("$.success").value(true));

            assertFalse(Boolean.TRUE.equals(stringRedisTemplate.hasKey(key)),
                    "logout 后 Redis Token 应该被删除");

            mockMvc.perform(get("/user/me").header("authorization", token))
                    .andExpect(status().isUnauthorized());
        } finally {
            stringRedisTemplate.delete(key);
        }
    }
}
