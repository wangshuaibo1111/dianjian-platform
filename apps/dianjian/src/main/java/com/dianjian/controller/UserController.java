package com.dianjian.controller;


import cn.hutool.core.bean.BeanUtil;
import com.dianjian.dto.LoginFormDTO;
import com.dianjian.dto.Result;
import com.dianjian.dto.UserDTO;
import com.dianjian.entity.User;
import com.dianjian.entity.UserInfo;
import com.dianjian.service.IUserInfoService;
import com.dianjian.agent.service.HandoffTicketService;
import com.dianjian.service.IUserService;
import com.dianjian.utils.UserHolder;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.web.bind.annotation.*;

import javax.annotation.Resource;
import javax.servlet.http.HttpSession;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * <p>
 * 前端控制器
 * </p>
 *
 * @author 虎哥
 */
@Slf4j
@RestController
@RequestMapping("/user")
public class UserController {

    @Resource
    private IUserService userService;

    @Resource
    private IUserInfoService userInfoService;

    @Resource
    private HandoffTicketService handoffTicketService;

    @Resource
    private StringRedisTemplate stringRedisTemplate;

    /** 仅演示环境开启：返回 Redis 中的验证码，方便本地前台登录。 */
    @Value("${DEMO_LOGIN_ENABLED:false}")
    private boolean demoLoginEnabled;

    /** 演示环境：读取当前手机号验证码；生产必须关闭。 */
    @GetMapping("/code/demo")
    public Result demoCode(@RequestParam("phone") String phone) {
        if (!demoLoginEnabled) {
            return Result.fail("演示验证码未开启");
        }
        String code = stringRedisTemplate.opsForValue().get("login:code:" + phone);
        if (code == null) {
            return Result.fail("验证码不存在或已过期");
        }
        return Result.ok(Collections.singletonMap("code", code));
    }

    /**
     * 签发一次性 handoff ticket，供 Java 前台跳转售后 Agent。
     *
     * <p>Java token 只存在 Redis 的 ticket value 中，不进入 URL。
     */
    @PostMapping("/handoff/ticket")
    public Result handoffTicket(
            @RequestHeader(value = "authorization", required = false) String authorization) {
        UserDTO user = UserHolder.getUser();
        if (user == null || user.getId() == null) {
            return Result.fail("请先登录");
        }
        String token = authorization == null ? "" : authorization.trim();
        if (token.toLowerCase().startsWith("bearer ")) {
            token = token.substring(7).trim();
        }
        if (token.isEmpty()) {
            return Result.fail("缺少登录凭证");
        }
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("ticket", handoffTicketService.issue(user.getId(), token));
        return Result.ok(data);
    }

    /**
     * 发送手机验证码
     */
    @PostMapping("code")
    public Result sendCode(@RequestParam("phone") String phone, HttpSession session) {
        // 发送短信验证码并保存验证码
        return userService.sendCode(phone, session);
    }

    /**
     * 登录功能
     * @param loginForm 登录参数，包含手机号、验证码；或者手机号、密码
     */
    @PostMapping("/login")
    public Result login(@RequestBody LoginFormDTO loginForm, HttpSession session){
        // 实现登录功能
        return userService.login(loginForm, session);
    }

    /**
     * 登出功能
     * @return 无
     */
    @PostMapping("/logout")
    public Result logout(@RequestHeader(value = "authorization", required = false) String token) {
        return userService.logout(token);
    }

    @GetMapping("/me")
    public Result me(){
        // 获取当前登录的用户并返回
        UserDTO user = UserHolder.getUser();
        return Result.ok(user);
    }

    @GetMapping("/info/{id}")
    public Result info(@PathVariable("id") Long userId){
        // 查询详情
        UserInfo info = userInfoService.getById(userId);
        if (info == null) {
            // 没有详情，应该是第一次查看详情
            return Result.ok();
        }
        info.setCreateTime(null);
        info.setUpdateTime(null);
        // 返回
        return Result.ok(info);
    }

    @GetMapping("/{id}")
    public Result queryUserById(@PathVariable("id") Long userId){
        // 查询详情
        User user = userService.getById(userId);
        if (user == null) {
            return Result.ok();
        }
        UserDTO userDTO = BeanUtil.copyProperties(user, UserDTO.class);
        // 返回
        return Result.ok(userDTO);
    }

    @GetMapping("/sign/status")
    public Result signStatus(){
        return userService.signStatus();
    }

    @PostMapping("/sign")
    public Result sign(){
        return userService.sign();
    }

    @GetMapping("/sign/count")
    public Result signCount(){
        return userService.signCount();
    }
}