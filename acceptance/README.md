# 店见三项目 E2E 验收脚本

## 前置条件

```text
Docker 七容器已启动
Java     http://localhost:8082
Agent    http://localhost:8000
RAG      http://localhost:8001
```

演示登录必须开启：

```dotenv
DEMO_LOGIN_ENABLED=true
UNIFIED_LOGIN_DEMO=true
```

演示秒杀券 `900000000001` 必须有库存。

## 运行

```bash
python acceptance/run_e2e.py
```

Windows PowerShell：

```powershell
python .\acceptance\run_e2e.py
```

可选环境变量：

```text
E2E_JAVA_URL
E2E_AGENT_URL
E2E_RAG_URL
E2E_SUPPORT_PHONE
E2E_ADMIN_PHONE
E2E_PHONE
E2E_VOUCHER_ID
```

## 流程

```text
客户登录
→ 秒杀下单
→ 模拟支付
→ Agent 提交退款
→ 客服批准
→ Java 退款 REFUNDING → REFUNDED
→ 客户/管理员权限 403
→ RAG 健康
```

脚本会在演示库创建一条测试订单和退款，不会自动删除；不要在生产库运行。

## 注意

支持账号和客户账号共用 Java 验证码冷却（60 秒）。  
如果客服验证码获取失败，等待 60 秒后再跑，或先在 Redis 清理对应 `login:code:cooldown:<phone>`。
