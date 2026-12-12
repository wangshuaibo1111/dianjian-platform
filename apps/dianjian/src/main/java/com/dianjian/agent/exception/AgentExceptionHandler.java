package com.dianjian.agent.exception;

import com.dianjian.dto.Result;
import lombok.extern.slf4j.Slf4j;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

/**
 * Agent 接口专用异常处理。
 *
 * <p>用 {@code basePackages} 限定生效范围，并通过 {@code HIGHEST_PRECEDENCE}
 * 保证优先于全局的 {@code WebExceptionAdvice}——
 * 后者会把所有 RuntimeException 统一吞成「服务器异常」，会丢掉 403/409/422 的语义。
 */
@Slf4j
@Order(Ordered.HIGHEST_PRECEDENCE)
@RestControllerAdvice(basePackages = "com.dianjian.agent.controller")
public class AgentExceptionHandler {

    @ExceptionHandler(AgentApiException.class)
    public ResponseEntity<Result> handleAgentApi(AgentApiException e) {
        log.warn("agent api rejected: code={}, msg={}", e.getCode(), e.getMessage());
        return ResponseEntity.status(e.getHttpStatus())
                .body(Result.fail(e.getCode(), e.getMessage()));
    }
}
