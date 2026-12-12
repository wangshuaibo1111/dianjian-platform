package com.dianjian.agent.security;

import com.dianjian.agent.config.AgentProperties;
import org.springframework.http.HttpStatus;
import org.springframework.web.servlet.HandlerInterceptor;

import javax.servlet.http.HttpServletRequest;
import javax.servlet.http.HttpServletResponse;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;

/**
 * 服务间令牌拦截器：保护 {@code /api/agent/**}。
 *
 * <p>与用户登录态是两回事：
 * <ul>
 *     <li>{@code Authorization} 证明「谁在操作」，用于订单归属校验；</li>
 *     <li>{@code X-Service-Token} 证明「调用方是受信任的 Agent 服务」。</li>
 * </ul>
 * 常规请求要求两者都通过；{@code /api/agent/refunds/delegated} 属于异步 HITL
 * 代执行，客户可能已退出登录，此时由签名确认令牌绑定用户，服务令牌仍必须通过。
 *
 * <p>未配置令牌时 fail-closed 返回 503，而不是放行——
 * 「忘记配置」绝不能等价于「没有鉴权」。
 */
public class AgentServiceTokenInterceptor implements HandlerInterceptor {

    private static final String HEADER = "X-Service-Token";

    private final AgentProperties properties;

    public AgentServiceTokenInterceptor(AgentProperties properties) {
        this.properties = properties;
    }

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler)
            throws Exception {
        if (!properties.isServiceTokenConfigured()) {
            writeError(response, HttpStatus.SERVICE_UNAVAILABLE, "SERVICE_TOKEN_NOT_CONFIGURED",
                    "服务间令牌未配置，Agent 接口已关闭");
            return false;
        }

        String provided = request.getHeader(HEADER);
        if (provided == null || !constantTimeEquals(properties.getServiceToken(), provided)) {
            writeError(response, HttpStatus.FORBIDDEN, "FORBIDDEN", "服务间令牌无效");
            return false;
        }
        return true;
    }

    /** 定长比较，避免通过响应时间猜出令牌前缀。 */
    private boolean constantTimeEquals(String expected, String actual) {
        return MessageDigest.isEqual(
                expected.getBytes(StandardCharsets.UTF_8),
                actual.getBytes(StandardCharsets.UTF_8));
    }

    private void writeError(HttpServletResponse response, HttpStatus status, String code, String message)
            throws Exception {
        response.setStatus(status.value());
        response.setContentType("application/json;charset=UTF-8");
        response.getWriter().write("{\"success\":false,\"code\":\"" + code
                + "\",\"errorMsg\":\"" + message + "\"}");
    }
}
