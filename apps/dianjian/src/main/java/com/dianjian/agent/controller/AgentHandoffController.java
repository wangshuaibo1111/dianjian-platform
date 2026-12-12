package com.dianjian.agent.controller;

import com.dianjian.agent.dto.HandoffConsumeRequest;
import com.dianjian.agent.exception.AgentApiException;
import com.dianjian.agent.service.HandoffTicketService;
import com.dianjian.dto.Result;
import com.dianjian.entity.User;
import com.dianjian.mapper.UserMapper;
import org.springframework.http.HttpStatus;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import javax.annotation.Resource;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * Agent 消费一次性 handoff ticket。
 *
 * <p>只允许服务令牌调用，不要求客户 Authorization；ticket 绑定 Java userId，
 * 消费后返回用户信息和服务端保存的 Java token，供 Agent 建立自己的会话。
 */
@RestController
@RequestMapping("/api/agent/handoff")
public class AgentHandoffController {

    @Resource
    private HandoffTicketService handoffTicketService;

    @Resource
    private UserMapper userMapper;

    @PostMapping("/consume")
    public Result consume(@RequestBody(required = false) HandoffConsumeRequest request) {
        if (request == null || request.getTicket() == null
                || request.getTicket().trim().isEmpty()) {
            throw AgentApiException.invalidParam("ticket 不能为空");
        }
        HandoffTicketService.HandoffTicket ticket =
                handoffTicketService.consume(request.getTicket().trim());
        if (ticket == null) {
            throw new AgentApiException(
                    HttpStatus.UNAUTHORIZED,
                    "HANDOFF_INVALID",
                    "handoff ticket 无效或已过期");
        }
        User user = userMapper.selectById(ticket.getUserId());
        if (user == null) {
            throw new AgentApiException(
                    HttpStatus.UNAUTHORIZED,
                    "HANDOFF_INVALID",
                    "handoff ticket 对应的用户不存在");
        }
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("id", user.getId());
        data.put("phone", user.getPhone());
        data.put("nickName", user.getNickName());
        data.put("icon", user.getIcon());
        // 只通过服务端响应传给 Agent；不进入浏览器 URL。
        data.put("javaToken", ticket.getJavaToken());
        return Result.ok(data);
    }
}
