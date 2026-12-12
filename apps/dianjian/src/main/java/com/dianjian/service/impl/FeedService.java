package com.dianjian.service.impl;

import com.dianjian.config.FeedPushProperties;
import com.dianjian.entity.Follow;
import com.dianjian.service.IFollowService;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.data.redis.core.RedisOperations;
import org.springframework.data.redis.core.SessionCallback;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ZSetOperations;
import org.springframework.stereotype.Service;

import java.util.List;
import java.util.Objects;
import java.util.concurrent.Executor;
import java.util.concurrent.RejectedExecutionException;
import java.util.stream.Collectors;

import static com.dianjian.utils.RedisConstants.FEED_KEY;
import static com.dianjian.utils.SystemConstants.FEED_MAX_SIZE;
import static com.dianjian.utils.SystemConstants.FEED_PUSH_BATCH;

/**
 * Feed 扇出服务：查询粉丝 + Pipeline ZADD + 收件箱裁剪。
 *
 * <p>大白话：博主发笔记时，给每个粉丝的收件箱塞一张“卡片”，
 * 塞完只保留最新 1000 张，旧的自动扔掉；用 Pipeline 一批批塞，避免 1 万粉丝时来回跑 1 万次。
 * 粉丝查询和推送都丢到有界线程池，发布接口只等 DB 保存。
 */
@Slf4j
@Service
public class FeedService {

    private final StringRedisTemplate stringRedisTemplate;
    private final IFollowService followService;
    private final FeedPushProperties feedPushProperties;
    private final Executor feedPushExecutor;

    public FeedService(StringRedisTemplate stringRedisTemplate,
                       IFollowService followService,
                       FeedPushProperties feedPushProperties,
                       @Qualifier("feedPushExecutor") Executor feedPushExecutor) {
        this.stringRedisTemplate = stringRedisTemplate;
        this.followService = followService;
        this.feedPushProperties = feedPushProperties;
        this.feedPushExecutor = feedPushExecutor;
    }

    /**
     * 异步扇出：查询粉丝 + Pipeline 推送都在线程池里执行。
     */
    public void pushBlogToFollowersAsync(Long authorId, Long blogId, long timestamp) {
        Runnable task = () -> {
            try {
                List<Follow> follows = followService.query()
                        .select("user_id")
                        .eq("follow_user_id", authorId)
                        .orderByAsc("id")
                        .list();
                List<Long> followerIds = follows.stream()
                        .map(Follow::getUserId)
                        .filter(Objects::nonNull)
                        .collect(Collectors.toList());
                pushBlogToFollowers(blogId, followerIds, timestamp);
            } catch (Exception e) {
                log.error("async feed push failed, authorId={}, blogId={}", authorId, blogId, e);
            }
        };

        if (!feedPushProperties.isAsyncEnabled()) {
            task.run();
            return;
        }
        try {
            feedPushExecutor.execute(task);
        } catch (RejectedExecutionException e) {
            // CallerRunsPolicy 一般不会走到这里；兜底同步执行，避免丢推送
            log.error("feed push rejected, fallback to inline, blogId={}", blogId, e);
            task.run();
        }
    }

    /**
     * 同步推送：测试和异步任务共用。
     */
    public void pushBlogToFollowers(Long blogId, List<Long> followerIds, long timestamp) {
        if (blogId == null || followerIds == null || followerIds.isEmpty()) {
            return;
        }
        String blogIdStr = String.valueOf(blogId);

        for (int from = 0; from < followerIds.size(); from += FEED_PUSH_BATCH) {
            int to = Math.min(from + FEED_PUSH_BATCH, followerIds.size());
            List<Long> batch = followerIds.subList(from, to);

            stringRedisTemplate.executePipelined(new SessionCallback<Object>() {
                @Override
                @SuppressWarnings("unchecked")
                public Object execute(RedisOperations operations) {
                    ZSetOperations<String, String> zSet = operations.opsForZSet();
                    for (Long followerId : batch) {
                        String key = FEED_KEY + followerId;
                        zSet.add(key, blogIdStr, timestamp);
                        zSet.removeRange(key, 0, -(FEED_MAX_SIZE + 1L));
                    }
                    return null;
                }
            });
        }
    }
}
