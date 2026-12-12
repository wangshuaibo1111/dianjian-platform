package com.dianjian.feed;

import com.dianjian.dto.Result;
import com.dianjian.dto.ScrollResult;
import com.dianjian.dto.UserDTO;
import com.dianjian.entity.Blog;
import com.dianjian.entity.Follow;
import com.dianjian.service.IBlogService;
import com.dianjian.service.IFollowService;
import com.dianjian.service.impl.FeedService;
import com.dianjian.utils.UserHolder;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ZSetOperations;

import javax.annotation.Resource;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

import static com.dianjian.utils.RedisConstants.FEED_KEY;
import static com.dianjian.utils.SystemConstants.FEED_MAX_SIZE;
import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

/**
 * Feed 集成测试。
 *
 * <p>需要本地 MySQL/Redis：
 * <pre>
 * RUN_INTEGRATION_TESTS=true \
 * DB_URL='jdbc:mysql://127.0.0.1:3307/dianjian?useSSL=false&serverTimezone=UTC&allowPublicKeyRetrieval=true' \
 * DB_USERNAME=root DB_PASSWORD=root REDIS_HOST=127.0.0.1 REDIS_PORT=6379 \
 * mvn -q -Dtest=FeedIntegrationTest test
 * </pre>
 */
@EnabledIfEnvironmentVariable(named = "RUN_INTEGRATION_TESTS", matches = "true")
@SpringBootTest
class FeedIntegrationTest {

    @Resource
    private FeedService feedService;
    @Resource
    private IBlogService blogService;
    @Resource
    private IFollowService followService;
    @Resource
    private StringRedisTemplate stringRedisTemplate;

    @Test
    void inboxShouldKeepLatest1000() {
        long followerId = 700001L;
        String key = FEED_KEY + followerId;
        stringRedisTemplate.delete(key);

        try {
            for (int i = 1; i <= 1500; i++) {
                feedService.pushBlogToFollowers((long) i,
                        Collections.singletonList(followerId),
                        1_000_000L + i);
            }

            Long size = stringRedisTemplate.opsForZSet().size(key);
            assertEquals((long) FEED_MAX_SIZE, size, "收件箱应该只保留 1000 条");
            assertNull(stringRedisTemplate.opsForZSet().score(key, "1"), "最旧的 500 条应该被裁掉");
            assertNotNull(stringRedisTemplate.opsForZSet().score(key, "501"), "第 501 条应该保留");
            assertNotNull(stringRedisTemplate.opsForZSet().score(key, "1500"), "最新一条应该保留");
        } finally {
            stringRedisTemplate.delete(key);
        }
    }

    @Test
    void saveBlogShouldFanOutToFollowers() throws InterruptedException {
        long followerId = 700003L;
        String feedKey = FEED_KEY + followerId;
        stringRedisTemplate.delete(feedKey);

        Follow follow = new Follow();
        follow.setUserId(followerId);
        follow.setFollowUserId(1L);
        Blog blog = null;
        try {
            assertTrue(Boolean.TRUE.equals(followService.save(follow)), "关注关系应该保存成功");

            UserDTO author = new UserDTO();
            author.setId(1L);
            UserHolder.saveUser(author);

            blog = new Blog();
            blog.setShopId(1L);
            blog.setTitle("feed-fanout-test");
            blog.setImages("x");
            blog.setContent("feed-fanout-test");
            blog.setLiked(0);
            blog.setComments(0);
            Result result = blogService.saveBlog(blog);
            assertTrue(Boolean.TRUE.equals(result.getSuccess()));

            // 异步扇出：等一小会儿，确认粉丝收件箱出现这篇笔记
            long deadline = System.currentTimeMillis() + 5000L;
            Double score = null;
            while (System.currentTimeMillis() < deadline) {
                score = stringRedisTemplate.opsForZSet()
                        .score(feedKey, String.valueOf(blog.getId()));
                if (score != null) {
                    break;
                }
                Thread.sleep(50L);
            }
            assertNotNull(score, "粉丝收件箱应该有这篇笔记");
        } finally {
            UserHolder.removeUser();
            stringRedisTemplate.delete(feedKey);
            if (blog != null && blog.getId() != null) {
                blogService.removeById(blog.getId());
            }
            if (follow.getId() != null) {
                followService.removeById(follow.getId());
            }
        }
    }

    @Test
    void cursorPaginationShouldHandleSameTimestamp() {
        long userId = 700002L;
        String feedKey = FEED_KEY + userId;
        stringRedisTemplate.delete(feedKey);

        List<Long> blogIds = new ArrayList<>();
        try {
            for (int i = 0; i < 25; i++) {
                Blog blog = new Blog();
                blog.setShopId(1L);
                blog.setUserId(1L);
                blog.setTitle("feed-test-" + i);
                blog.setImages("x");
                blog.setContent("feed-test-" + i);
                blog.setLiked(0);
                blog.setComments(0);
                assertTrue(Boolean.TRUE.equals(blogService.save(blog)), "测试笔记应该保存成功");
                blogIds.add(blog.getId());
            }

            long timestamp = 1_700_000_000_000L;
            ZSetOperations<String, String> zSet = stringRedisTemplate.opsForZSet();
            for (Long blogId : blogIds) {
                zSet.add(feedKey, String.valueOf(blogId), timestamp);
            }

            UserDTO user = new UserDTO();
            user.setId(userId);
            UserHolder.saveUser(user);

            ScrollResult page1 = query(timestamp, 0);
            assertEquals(10, page1.getList().size(), "第一页 10 条");
            assertEquals(timestamp, page1.getMinTime());
            assertEquals(10, page1.getOffset(), "同分记录 offset 应为 10");

            ScrollResult page2 = query(page1.getMinTime(), page1.getOffset());
            assertEquals(10, page2.getList().size(), "第二页 10 条");

            ScrollResult page3 = query(page2.getMinTime(), page2.getOffset());
            assertEquals(5, page3.getList().size(), "第三页 5 条");

            Set<Long> seen = new HashSet<>();
            addIds(seen, page1);
            addIds(seen, page2);
            addIds(seen, page3);
            assertEquals(25, seen.size(), "三页合计不重不漏");
        } finally {
            UserHolder.removeUser();
            stringRedisTemplate.delete(feedKey);
            if (!blogIds.isEmpty()) {
                blogService.removeByIds(blogIds);
            }
        }
    }

    private ScrollResult query(long max, int offset) {
        Result result = blogService.queryBlogOfFollow(max, offset);
        assertTrue(Boolean.TRUE.equals(result.getSuccess()));
        assertNotNull(result.getData(), "空结果也应该返回 ScrollResult，而不是 null");
        return (ScrollResult) result.getData();
    }

    private void addIds(Set<Long> seen, ScrollResult page) {
        for (Object obj : page.getList()) {
            seen.add(((Blog) obj).getId());
        }
    }
}
