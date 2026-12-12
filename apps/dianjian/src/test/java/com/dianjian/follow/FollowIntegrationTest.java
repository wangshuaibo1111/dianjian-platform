package com.dianjian.follow;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.dianjian.dto.UserDTO;
import com.dianjian.entity.Follow;
import com.dianjian.service.IFollowService;
import com.dianjian.utils.UserHolder;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.data.redis.core.StringRedisTemplate;

import javax.annotation.Resource;

import static com.dianjian.utils.RedisConstants.FOLLOWS_KEY;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * 关注幂等 + 唯一索引集成测试。
 *
 * <p>需要本地 MySQL/Redis 和 migration：
 * <pre>
 * RUN_INTEGRATION_TESTS=true \
 * DB_URL='jdbc:mysql://127.0.0.1:3307/dianjian?useSSL=false&serverTimezone=UTC&allowPublicKeyRetrieval=true' \
 * DB_USERNAME=root DB_PASSWORD=root REDIS_HOST=127.0.0.1 REDIS_PORT=6379 \
 * mvn -q -Dtest=FollowIntegrationTest test
 * </pre>
 */
@EnabledIfEnvironmentVariable(named = "RUN_INTEGRATION_TESTS", matches = "true")
@SpringBootTest
class FollowIntegrationTest {

    @Resource
    private IFollowService followService;
    @Resource
    private StringRedisTemplate stringRedisTemplate;

    @Test
    void followShouldBeIdempotentAndUniqueIndexShouldGuard() {
        long userId = 1L;
        long followUserId = 2L;
        String key = FOLLOWS_KEY + userId;

        cleanUp(userId, followUserId, key);
        UserDTO user = new UserDTO();
        user.setId(userId);
        UserHolder.saveUser(user);

        try {
            assertTrue(Boolean.TRUE.equals(followService.follow(followUserId, true).getSuccess()));
            assertTrue(Boolean.TRUE.equals(followService.follow(followUserId, true).getSuccess()));
            assertEquals(1, count(userId, followUserId), "重复关注只能有 1 条记录");
            assertTrue(Boolean.TRUE.equals(stringRedisTemplate.opsForSet()
                    .isMember(key, String.valueOf(followUserId))));

            assertTrue(Boolean.TRUE.equals(followService.follow(followUserId, false).getSuccess()));
            assertTrue(Boolean.TRUE.equals(followService.follow(followUserId, false).getSuccess()));
            assertEquals(0, count(userId, followUserId), "重复取关后应该没有记录");
            assertFalse(Boolean.TRUE.equals(stringRedisTemplate.opsForSet()
                    .isMember(key, String.valueOf(followUserId))));

            Follow first = new Follow();
            first.setUserId(userId);
            first.setFollowUserId(followUserId);
            assertTrue(Boolean.TRUE.equals(followService.save(first)));

            Follow duplicate = new Follow();
            duplicate.setUserId(userId);
            duplicate.setFollowUserId(followUserId);
            assertThrows(DuplicateKeyException.class, () -> followService.save(duplicate),
                    "唯一索引应该挡住第二条关注");
        } finally {
            cleanUp(userId, followUserId, key);
            UserHolder.removeUser();
        }
    }

    private int count(long userId, long followUserId) {
        Integer count = followService.query()
                .eq("user_id", userId)
                .eq("follow_user_id", followUserId)
                .count();
        return count == null ? 0 : count;
    }

    private void cleanUp(long userId, long followUserId, String key) {
        followService.remove(new QueryWrapper<Follow>()
                .eq("user_id", userId)
                .eq("follow_user_id", followUserId));
        stringRedisTemplate.opsForSet().remove(key, String.valueOf(followUserId));
    }
}
