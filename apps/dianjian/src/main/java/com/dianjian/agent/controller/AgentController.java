package com.dianjian.agent.controller;

import com.dianjian.agent.dto.CancelOrderRequest;
import com.dianjian.agent.dto.SubmitRefundRequest;
import com.dianjian.agent.service.AgentOrderService;
import com.dianjian.dto.Result;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import javax.annotation.Resource;

/**
 * Agent 权威层入口。
 *
 * <p>这是 AI Agent（项目三，Python 侧）唯一被允许访问的业务接口。
 * 设计约束：
 * <ul>
 *     <li>只读接口用 GET，写接口一律 POST 且强制携带幂等键；</li>
 *     <li>写接口默认必须同时满足：服务令牌（拦截器）+ 用户登录态 + 人工确认令牌；</li>
 *     <li>异步 HITL 代执行接口用服务令牌 + 确认令牌，不要求客户登录态；</li>
 *     <li>不暴露任何「直接改状态」的接口，状态推进只能由本层内部完成。</li>
 * </ul>
 *
 * <p>完整契约见 portfolio-docs/agent-api-contract.md。
 */
@RestController
@RequestMapping("/api/agent")
public class AgentController {

    @Resource
    private AgentOrderService agentOrderService;

    /** 查询当前用户的订单列表（只读） */
    @GetMapping("/orders")
    public Result listOrders(@RequestHeader(value = "X-Trace-Id", required = false) String traceId) {
        return Result.ok(agentOrderService.listOrders(traceId));
    }

    /** 查询订单详情（只读） */
    @GetMapping("/orders/{orderId}")
    public Result getOrder(@PathVariable("orderId") Long orderId,
                           @RequestHeader(value = "X-Trace-Id", required = false) String traceId) {
        return Result.ok(agentOrderService.getOrder(orderId, traceId));
    }

    /** 查询物流（只读） */
    @GetMapping("/orders/{orderId}/logistics")
    public Result getLogistics(@PathVariable("orderId") Long orderId,
                               @RequestHeader(value = "X-Trace-Id", required = false) String traceId) {
        return Result.ok(agentOrderService.getLogistics(orderId, traceId));
    }

    /** 取消订单（写操作，需人工确认 + 幂等键） */
    @PostMapping("/orders/{orderId}/cancel")
    public Result cancelOrder(@PathVariable("orderId") Long orderId,
                              @RequestBody(required = false) CancelOrderRequest request,
                              @RequestHeader(value = "X-Idempotency-Key", required = false) String idempotencyKey,
                              @RequestHeader(value = "X-Trace-Id", required = false) String traceId) {
        CancelOrderRequest body = request == null ? new CancelOrderRequest() : request;
        return Result.ok(agentOrderService.cancelOrder(orderId, body, idempotencyKey, traceId));
    }

    /** 申请退款（写操作，需人工确认 + 幂等键） */
    @PostMapping("/refunds")
    public Result submitRefund(@RequestBody(required = false) SubmitRefundRequest request,
                               @RequestHeader(value = "X-Idempotency-Key", required = false) String idempotencyKey,
                               @RequestHeader(value = "X-Trace-Id", required = false) String traceId) {
        return Result.ok(agentOrderService.submitRefund(request, idempotencyKey, traceId));
    }

    /**
     * 服务端代执行退款：服务令牌 + 确认令牌，不要求客户 Authorization。
     *
     * <p>确认令牌绑定 orderId + userId，业务层仍会校验订单归属；
     * 适用于「客户已退出登录，但客服已经批准」的异步 HITL 场景。
     */
    @PostMapping("/refunds/delegated")
    public Result submitRefundDelegated(@RequestBody(required = false) SubmitRefundRequest request,
                                        @RequestHeader(value = "X-Idempotency-Key", required = false) String idempotencyKey,
                                        @RequestHeader(value = "X-Trace-Id", required = false) String traceId) {
        return Result.ok(agentOrderService.submitRefundDelegated(request, idempotencyKey, traceId));
    }

    /** 查询当前用户的退款单列表（只读） */
    @GetMapping("/refunds")
    public Result listRefunds(@RequestHeader(value = "X-Trace-Id", required = false) String traceId) {
        return Result.ok(agentOrderService.listRefunds(traceId));
    }

    /** 查询退款状态（只读） */
    @GetMapping("/refunds/{refundId}")
    public Result getRefund(@PathVariable("refundId") Long refundId,
                            @RequestHeader(value = "X-Trace-Id", required = false) String traceId) {
        return Result.ok(agentOrderService.getRefund(refundId, traceId));
    }
}
