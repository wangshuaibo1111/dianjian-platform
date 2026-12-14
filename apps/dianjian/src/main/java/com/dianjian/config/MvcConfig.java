package com.dianjian.config;

import com.dianjian.agent.config.AgentProperties;
import com.dianjian.agent.security.AgentServiceTokenInterceptor;
import com.dianjian.utils.AdminInterceptor;
import com.dianjian.utils.LoginInterceptor;
import com.dianjian.utils.RefreshTokenInterceptor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Configuration;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.web.servlet.config.annotation.InterceptorRegistry;
import org.springframework.web.servlet.config.annotation.ResourceHandlerRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

import javax.annotation.Resource;
import java.nio.file.Paths;

@Configuration
public class MvcConfig implements WebMvcConfigurer {

    @Resource
    private StringRedisTemplate stringRedisTemplate;

    @Resource
    private AgentProperties agentProperties;

    @Value("${hmdp.upload.dir:./uploads/}")
    private String uploadDir;

    @Override
    public void addResourceHandlers(ResourceHandlerRegistry registry) {
        // 笔记图片上传到本地 uploads/blogs；通过 /blogs/** 提供读取。
        String location = Paths.get(uploadDir).toAbsolutePath().normalize().toUri().toString();
        if (!location.endsWith("/")) {
            location += "/";
        }
        registry.addResourceHandler("/blogs/**").addResourceLocations(location);
    }

    @Override
    public void addInterceptors(InterceptorRegistry registry) {
        // 登录拦截器
        registry.addInterceptor(new LoginInterceptor())
                .excludePathPatterns(
                        "/shop/**",
                        "/voucher/**",
                        "/shop-type/**",
                        "/upload/**",
                        "/blogs/**",
                        "/blog/hot",
                        "/user/code",
                        "/user/code/demo",
                        "/user/login",
                        // 服务端代执行：服务令牌 + 确认令牌鉴权，不要求客户登录态。
                        "/api/agent/refunds/delegated",
                        // handoff ticket 消费：服务令牌 + 一次性 ticket，不要求客户登录态。
                        "/api/agent/handoff/consume",
                        // Agent 管理员改角色后同步到 Java；只校验服务令牌。
                        "/api/agent/users/**"
                ).order(1);
        // token刷新的拦截器
        registry.addInterceptor(new RefreshTokenInterceptor(stringRedisTemplate)).addPathPatterns("/**").order(0);
        // 管理写接口：GET 仍然公开；POST/PUT 必须 admin。
        registry.addInterceptor(new AdminInterceptor())
                .addPathPatterns("/shop/**", "/voucher/**")
                .order(1);
        // Agent 服务间令牌：只保护 /api/agent/**，与用户登录态叠加生效
        // 顺序在登录拦截器之后，保证未登录先返回 401，再接令牌校验
        registry.addInterceptor(new AgentServiceTokenInterceptor(agentProperties))
                .addPathPatterns("/api/agent/**")
                .order(2);
    }
}
