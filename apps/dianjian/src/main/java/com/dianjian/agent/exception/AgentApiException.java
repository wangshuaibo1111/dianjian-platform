package com.dianjian.agent.exception;

import org.springframework.http.HttpStatus;

/**
 * Agent 接口的业务异常。
 *
 * <p>HTTP 状态码表达错误大类，{@code code} 表达具体原因，
 * 两者一起构成 agent-api-contract.md §4 的错误码表。
 * 由 {@link AgentExceptionHandler} 统一转成 {@code Result}。
 */
public class AgentApiException extends RuntimeException {

    private static final long serialVersionUID = 1L;

    private final HttpStatus httpStatus;

    private final String code;

    public AgentApiException(HttpStatus httpStatus, String code, String message) {
        super(message);
        this.httpStatus = httpStatus;
        this.code = code;
    }

    public HttpStatus getHttpStatus() {
        return httpStatus;
    }

    public String getCode() {
        return code;
    }

    // ---------- 常用错误码，避免各处手写字符串 ----------

    public static AgentApiException invalidParam(String message) {
        return new AgentApiException(HttpStatus.BAD_REQUEST, "INVALID_PARAM", message);
    }

    public static AgentApiException forbidden(String message) {
        return new AgentApiException(HttpStatus.FORBIDDEN, "FORBIDDEN", message);
    }

    public static AgentApiException orderNotFound() {
        return new AgentApiException(HttpStatus.NOT_FOUND, "ORDER_NOT_FOUND", "订单不存在");
    }

    public static AgentApiException refundNotFound() {
        return new AgentApiException(HttpStatus.NOT_FOUND, "REFUND_NOT_FOUND", "退款单不存在");
    }

    public static AgentApiException idempotencyConflict() {
        return new AgentApiException(HttpStatus.CONFLICT, "IDEMPOTENCY_CONFLICT",
                "同一幂等键对应了不同的请求体");
    }

    public static AgentApiException idempotencyInProgress() {
        return new AgentApiException(HttpStatus.CONFLICT, "IDEMPOTENCY_IN_PROGRESS",
                "相同幂等键的请求正在处理中，请稍后重试");
    }

    public static AgentApiException orderStatusConflict(String message) {
        return new AgentApiException(HttpStatus.CONFLICT, "ORDER_STATUS_CONFLICT", message);
    }

    public static AgentApiException businessRuleViolation(String message) {
        return new AgentApiException(HttpStatus.UNPROCESSABLE_ENTITY, "BUSINESS_RULE_VIOLATION", message);
    }

    public static AgentApiException confirmationRequired(String message) {
        return new AgentApiException(HttpStatus.UNPROCESSABLE_ENTITY, "CONFIRMATION_REQUIRED", message);
    }

    public static AgentApiException serviceNotConfigured() {
        return new AgentApiException(HttpStatus.SERVICE_UNAVAILABLE, "SERVICE_TOKEN_NOT_CONFIGURED",
                "服务间令牌未配置，Agent 接口已关闭");
    }
}
