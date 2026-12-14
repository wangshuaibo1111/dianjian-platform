package com.dianjian.agent.controller;

import com.dianjian.agent.dto.RoleSyncRequest;
import com.dianjian.dto.Result;
import com.dianjian.entity.User;
import com.dianjian.service.IUserService;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import javax.annotation.Resource;

/**
 * Agent 角色同步入口，只允许服务令牌调用。
 *
 * <p>Agent 是平台角色源，Java 保留一份镜像用于管理接口鉴权；两边不能各自维护一套角色。</p>
 */
@RestController
@RequestMapping("/api/agent/users")
public class AgentUserRoleController {

    @Resource
    private IUserService userService;

    @PostMapping("/{userId}/role")
    public Result syncRole(@PathVariable("userId") Long userId,
                           @RequestBody RoleSyncRequest request) {
        String role = request == null ? null : request.getRole();
        if (!"user".equals(role) && !"agent".equals(role) && !"admin".equals(role)) {
            return Result.fail("角色只能是 user、agent 或 admin");
        }
        User user = userService.getById(userId);
        if (user == null) {
            return Result.fail("用户不存在");
        }
        boolean updated = userService.update()
                .set("role", role)
                .eq("id", userId)
                .update();
        return updated ? Result.ok() : Result.fail("角色同步失败");
    }
}
