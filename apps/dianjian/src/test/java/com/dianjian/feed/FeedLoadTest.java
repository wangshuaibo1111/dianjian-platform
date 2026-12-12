package com.dianjian.feed;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.dianjian.dto.Result;
import com.dianjian.dto.UserDTO;
import com.dianjian.entity.Blog;
import com.dianjian.entity.Follow;
import com.dianjian.service.IBlogService;
import com.dianjian.service.IFollowService;
import com.dianjian.utils.UserHolder;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.data.redis.core.StringRedisTemplate;

import javax.annotation.Resource;
import java.util.ArrayList;
import java.util.List;

import static com.dianjian.utils.RedisConstants.FEED_KEY;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Feed 1 万粉丝推送测试。
 *
 * <p>需要本地 MySQL/Redis：
 * <pre>
 * RUN_LOAD_TESTS=true \
 * DB_URL='jdbc:mysql://127.0.0.1:3307/dianjian?useSSL=false&serverTimezone=UTC&allowPublicKeyRetrieval=true' \
 * DB_USERNAME=root DB_PASSWORD=root REDIS_HOST=127.0.0.1 REDIS_PORT=6379 \
 * mvn -q -Dtest=FeedLoadTest test
 * </pre>
 */
@EnabledIfEnvironmentVariable(named = "RUN_LOAD_TESTS", matches = "true")
@SpringBootTest
class FeedLoadTest {

    private static final long AUTHOR_ID = 990001L;
    private static final int FOLLOWER_COUNT = 10000;
    private static final long FOLLOWER_BASE = 800000L;

    @Resource
    private IBlogService blogService;
    @Resource
    private IFollowService followService;
    @Resource
    private StringRedisTemplate stringRedisTemplate;

    @Test
    void tenThousandFollowersShouldNotBlockPublish() throws InterruptedException {
        cleanUp();

        UserDTO author = new UserDTO();
        author.setId(AUTHOR_ID);
        UserHolder.saveUser(author);

        Blog blog = null;
        try {
            List<Follow> follows = new ArrayList<>(FOLLOWER_COUNT);
            for (int i = 0; i < FOLLOWER_COUNT; i++) {
                Follow follow = new Follow();
                follow.setUserId(FOLLOWER_BASE + i);
                follow.setFollowUserId(AUTHOR_ID);
                follows.add(follow);
            }
            assertTrue(Boolean.TRUE.equals(followService.saveBatch(follows, 500)),
                    "1 万粉丝关系应该保存成功");

            blog = new Blog();
            blog.setShopId(1L);
            blog.setTitle("feed-load-test");
            blog.setImages("x");
            blog.setContent("feed-load-test");
            blog.setLiked(0);
            blog.setComments(0);

            long start = System.currentTimeMillis();
            Result result = blogService.saveBlog(blog);
            long apiMs = System.currentTimeMillis() - start;
            assertTrue(Boolean.TRUE.equals(result.getSuccess()));

            // 最后一个粉丝（orderByAsc id）收到笔记，说明 1 万次推送完成
            long lastFollower = FOLLOWER_BASE + FOLLOWER_COUNT - 1;
            String lastKey = FEED_KEY + lastFollower;
            String blogIdStr = String.valueOf(blog.getId());
            long deadline = start + 60000L;
            Double score = null;
            while (System.currentTimeMillis() < deadline) {
                score = stringRedisTemplate.opsForZSet().score(lastKey, blogIdStr);
                if (score != null) {
                    break;
                }
                Thread.sleep(50L);
            }
            long pushMs = System.currentTimeMillis() - start;
            assertNotNull(score, "最后一个粉丝应该收到笔记");

            System.out.println("FEED_LOAD followers=" + FOLLOWER_COUNT
                    + " apiMs=" + apiMs + " totalMs=" + pushMs);
        } finally {
            UserHolder.removeUser();
            if (blog != null && blog.getId() != null) {
                blogService.removeById(blog.getId());
            }
            cleanUp();
        }
    }

    private void cleanUp() {
        followService.remove(new QueryWrapper<Follow>().eq("follow_user_id", AUTHOR_ID));

        List<String> keys = new ArrayList<>(FOLLOWER_COUNT);
        for (int i = 0; i < FOLLOWER_COUNT; i++) {
            keys.add(FEED_KEY + (FOLLOWER_BASE + i));
        }
        stringRedisTemplate.delete(keys);
    }
}
