package com.dianjian.agent.service;

import com.baomidou.mybatisplus.core.conditions.query.QueryWrapper;
import com.dianjian.agent.entity.AgentIdempotencyRecord;
import com.dianjian.agent.exception.AgentApiException;
import com.dianjian.agent.mapper.AgentIdempotencyMapper;
import lombok.extern.slf4j.Slf4j;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;

/**
 * 写操作幂等控制。
 *
 * <p>三步协议：
 * <ol>
 *     <li>{@link #begin} —— 抢占幂等键。已存在则按「重放」返回首次结果；</li>
 *     <li>执行业务（退款/取消）；</li>
 *     <li>{@link #complete} 记录结果，或 {@link #abort} 释放幂等键。</li>
 * </ol>
 *
 * <p>关键取舍：<b>业务失败时释放幂等键</b>。因为失败意味着操作没有发生，
 * 用户修正参数后用同一个 key 重试是合理诉求；如果连错误也缓存，
 * 用户就得换 key 才能重试，反而破坏幂等语义。
 */
@Slf4j
@Service
public class AgentIdempotencyService {

    /** 抢占后迟迟没有结果的记录，超过这个秒数允许接管 */
    private static final long STALE_SECONDS = 60;

    private final AgentIdempotencyMapper idempotencyMapper;

    public AgentIdempotencyService(AgentIdempotencyMapper idempotencyMapper) {
        this.idempotencyMapper = idempotencyMapper;
    }

    /**
     * 抢占幂等键。
     *
     * @return 首次执行的响应 JSON（重放场景）；返回 {@code null} 表示本次请求抢到了执行权
     * @throws AgentApiException 同键不同体（409）或并发未完成（409）
     */
    public String begin(String scope, String key, Long userId, String requestHash) {
        AgentIdempotencyRecord existing = find(scope, key);
        if (existing != null) {
            if (!existing.getRequestHash().equals(requestHash)) {
                throw AgentApiException.idempotencyConflict();
            }
            if (existing.getResponseJson() != null) {
                return existing.getResponseJson();
            }
            if (isStale(existing)) {
                // 上一个请求很可能已经挂了，释放后重新抢占
                log.warn("接管超时未完成的幂等记录 scope={} key={}", scope, key);
                idempotencyMapper.deleteById(existing.getId());
            } else {
                throw AgentApiException.idempotencyInProgress();
            }
        }

        try {
            idempotencyMapper.insert(new AgentIdempotencyRecord()
                    .setIdempotencyKey(key)
                    .setScope(scope)
                    .setUserId(userId)
                    .setRequestHash(requestHash)
                    .setCreatedAt(LocalDateTime.now()));
        } catch (DuplicateKeyException e) {
            // 并发：另一个请求刚好抢先插入，按重放处理
            AgentIdempotencyRecord other = find(scope, key);
            if (other != null && other.getResponseJson() != null) {
                return other.getResponseJson();
            }
            throw AgentApiException.idempotencyInProgress();
        }
        return null;
    }

    /** 记录首次执行的响应，后续同 key 请求原样返回。 */
    public void complete(String scope, String key, String responseJson) {
        try {
            AgentIdempotencyRecord update = new AgentIdempotencyRecord();
            update.setResponseJson(responseJson);
            idempotencyMapper.update(update, new QueryWrapper<AgentIdempotencyRecord>()
                    .eq("scope", scope)
                    .eq("idempotency_key", key));
        } catch (Exception e) {
            // 结果已落库但幂等记录没更新：重试会看到 IN_PROGRESS 并在 60 秒后被接管
            log.error("写入幂等结果失败 scope={} key={}", scope, key, e);
        }
    }

    /** 业务失败时释放幂等键，允许用户用同一个 key 重试。 */
    public void abort(String scope, String key) {
        try {
            idempotencyMapper.delete(new QueryWrapper<AgentIdempotencyRecord>()
                    .eq("scope", scope)
                    .eq("idempotency_key", key));
        } catch (Exception e) {
            log.warn("释放幂等键失败 scope={} key={}", scope, key, e);
        }
    }

    private AgentIdempotencyRecord find(String scope, String key) {
        return idempotencyMapper.selectOne(new QueryWrapper<AgentIdempotencyRecord>()
                .eq("scope", scope)
                .eq("idempotency_key", key));
    }

    private boolean isStale(AgentIdempotencyRecord record) {
        return record.getCreatedAt() != null
                && record.getCreatedAt().plusSeconds(STALE_SECONDS).isBefore(LocalDateTime.now());
    }
}
