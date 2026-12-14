package com.dianjian.utils;

import org.springframework.web.servlet.HandlerInterceptor;

import javax.servlet.http.HttpServletRequest;
import javax.servlet.http.HttpServletResponse;

public class LoginInterceptor implements HandlerInterceptor {

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) throws Exception {
        // 资源路径显式放行：上传图片/笔记图片不需要登录 Cookie。
        // 这些路径在 MvcConfig 中也有 exclude，显式判断用于兜底不同 PathMatcher 行为。
        String uri = request.getRequestURI();
        if (uri.startsWith("/upload/") || uri.startsWith("/blogs/")) {
            return true;
        }
        // 1.判断是否需要拦截（ThreadLocal中是否有用户）
        if (UserHolder.getUser() == null) {
            // 没有，需要拦截，设置状态码
            response.setStatus(401);
            // 附带一个简短的 JSON，让 Agent 等程序化调用方能拿到明确的错误码
            response.setContentType("application/json;charset=UTF-8");
            response.getWriter().write("{\"success\":false,\"code\":\"UNAUTHORIZED\",\"errorMsg\":\"未登录或登录已过期\"}");
            // 拦截
            return false;
        }
        // 有用户，则放行
        return true;
    }
}
