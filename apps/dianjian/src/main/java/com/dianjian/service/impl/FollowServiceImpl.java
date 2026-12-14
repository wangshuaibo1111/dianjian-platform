package com.dianjian.service.impl;

import cn.hutool.core.bean.BeanUtil;
import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.baomidou.mybatisplus.extension.service.impl.ServiceImpl;
import com.dianjian.dto.Result;
import com.dianjian.dto.UserDTO;
import com.dianjian.entity.Blog;
import com.dianjian.entity.Follow;
import com.dianjian.mapper.BlogMapper;
import com.dianjian.mapper.FollowMapper;
import com.dianjian.service.IFollowService;
import com.dianjian.service.IUserService;
import com.dianjian.utils.UserHolder;
import lombok.extern.slf4j.Slf4j;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

import javax.annotation.Resource;
import java.time.ZoneId;
import java.util.Collections;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;

import static com.dianjian.utils.RedisConstants.FEED_KEY;
import static com.dianjian.utils.RedisConstants.FOLLOWS_KEY;
import static com.dianjian.utils.SystemConstants.FEED_MAX_SIZE;

/**
 * <p>
 * 服务实现类
 * </p>
 *
 * @author 虎哥
 * @since 2021-12-22
 */
@Slf4j
@Service
public class FollowServiceImpl extends ServiceImpl<FollowMapper, Follow> implements IFollowService {

    @Resource
    private StringRedisTemplate stringRedisTemplate;
    @Resource
    private IUserService userService;
    @Resource
    private BlogMapper blogMapper;

    @Override
    public Result follow(Long followUserId, Boolean isFollow) {
        // 1.获取登录用户
        Long userId = UserHolder.getUser().getId();
        if (userId.equals(followUserId)) {
            return Result.fail("不能关注自己");
        }
        String key = FOLLOWS_KEY + userId;
        // 2.关注/取关
        if (Boolean.TRUE.equals(isFollow)) {
            // 2.1 先查后插，挡住大部分重复
            boolean exists = query()
                    .eq("user_id", userId)
                    .eq("follow_user_id", followUserId)
                    .count() > 0;
            if (!exists) {
                Follow follow = new Follow();
                follow.setUserId(userId);
                follow.setFollowUserId(followUserId);
                try {
                    save(follow);
                } catch (DuplicateKeyException e) {
                    // 2.2 并发下另一个请求已经插入，唯一索引兜底
                    log.warn("duplicate follow ignored, userId={}, followUserId={}",
                            userId, followUserId);
                }
            }
            // SADD 本身幂等
            stringRedisTemplate.opsForSet().add(key, followUserId.toString());
            // 关注后回填作者最近笔记，避免关注动态为空
            backfillAuthorBlogs(userId, followUserId);
        } else {
            // 3.取关：删除 DB + SREM 都幂等
            remove(new QueryWrapper<Follow>()
                    .eq("user_id", userId).eq("follow_user_id", followUserId));
            stringRedisTemplate.opsForSet().remove(key, followUserId.toString());
        }
        return Result.ok();
    }

    /**
     * 关注动作发生时，把作者最近笔记补进粉丝收件箱。
     *
     * <p>Feed 是推模式，之前只推“关注之后新发布”的笔记；不回填会让用户
     * 刚关注却看不到作者已有内容。ZSet 同一 blogId 重新 ZADD 是幂等的。</p>
     */
    private void backfillAuthorBlogs(Long followerId, Long authorId) {
        List<Blog> blogs = blogMapper.selectList(new QueryWrapper<Blog>()
                .eq("user_id", authorId)
                .orderByDesc("create_time")
                .last("limit 20"));
        if (blogs.isEmpty()) {
            return;
        }
        String feedKey = FEED_KEY + followerId;
        for (Blog blog : blogs) {
            long score = blog.getCreateTime() == null
                    ? System.currentTimeMillis()
                    : blog.getCreateTime().atZone(ZoneId.systemDefault()).toInstant().toEpochMilli();
            stringRedisTemplate.opsForZSet().add(feedKey, blog.getId().toString(), score);
        }
        Long size = stringRedisTemplate.opsForZSet().zCard(feedKey);
        if (size != null && size > FEED_MAX_SIZE) {
            stringRedisTemplate.opsForZSet().removeRange(feedKey, 0, size - FEED_MAX_SIZE - 1);
        }
    }

    @Override
    public Result isFollow(Long followUserId) {
        // 1.获取登录用户
        Long userId = UserHolder.getUser().getId();
        // 2.查询是否关注 select count(*) from tb_follow where user_id = ? and follow_user_id = ?
        Integer count = query().eq("user_id", userId).eq("follow_user_id", followUserId).count();
        // 3.判断
        return Result.ok(count > 0);
    }

    @Override
    public Result followCommons(Long id) {
        // 1.获取当前用户
        Long userId = UserHolder.getUser().getId();
        String key = FOLLOWS_KEY + userId;
        // 2.求交集
        String key2 = FOLLOWS_KEY + id;
        Set<String> intersect = stringRedisTemplate.opsForSet().intersect(key, key2);
        if (intersect == null || intersect.isEmpty()) {
            // 无交集
            return Result.ok(Collections.emptyList());
        }
        // 3.解析id集合
        List<Long> ids = intersect.stream().map(Long::valueOf).collect(Collectors.toList());
        // 4.查询用户
        List<UserDTO> users = userService.listByIds(ids)
                .stream()
                .map(user -> BeanUtil.copyProperties(user, UserDTO.class))
                .collect(Collectors.toList());
        return Result.ok(users);
    }
}
