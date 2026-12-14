package com.dianjian.utils;

import com.dianjian.dto.UserDTO;
import org.springframework.web.servlet.HandlerInterceptor;

import javax.servlet.http.HttpServletRequest;
import javax.servlet.http.HttpServletResponse;

/**
 * 管理接口鉴权：店铺/优惠券的写操作只允许 admin。
 *
 * <p>公开读取接口（GET）继续放行；登录拦截器原本排除了 /shop/** 和
 * /voucher/**，所以这里必须补上角色校验，不能只靠前端隐藏按钮。</p>
 */
public class AdminInterceptor implements HandlerInterceptor {

    @Override
    public boolean preHandle(HttpServletRequest request, HttpServletResponse response, Object handler) throws Exception {
        if ("GET".equalsIgnoreCase(request.getMethod())) {
            return true;
        }
        UserDTO user = UserHolder.getUser();
        if (user == null) {
            response.setStatus(401);
            response.setContentType("application/json;charset=UTF-8");
            response.getWriter().write("{\"success\":false,\"code\":\"UNAUTHORIZED\",\"errorMsg\":\"请先登录\"}");
            return false;
        }
        if (!"admin".equalsIgnoreCase(user.getRole())) {
            response.setStatus(403);
            response.setContentType("application/json;charset=UTF-8");
            response.getWriter().write("{\"success\":false,\"code\":\"FORBIDDEN\",\"errorMsg\":\"仅管理员可执行此操作\"}");
            return false;
        }
        return true;
    }
}
