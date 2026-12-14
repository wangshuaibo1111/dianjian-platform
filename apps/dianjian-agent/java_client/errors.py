"""Java 权威层错误类型与中文话术映射。"""

from __future__ import annotations

# code -> 用户可读消息。集中维护，评测与前端都从这里取口径。
USER_MESSAGES = {
    "INVALID_PARAM": "请求参数不合法，请检查后重试",
    "UNAUTHORIZED": "登录已过期，请重新登录",
    "FORBIDDEN": "无权执行该操作",
    "ORDER_NOT_FOUND": "订单不存在或无权访问",
    "REFUND_NOT_FOUND": "退款申请不存在或无权访问",
    "LOGISTICS_NOT_FOUND": "该订单暂无物流信息",
    "IDEMPOTENCY_CONFLICT": "重复提交的内容与首次不一致，请勿更换参数重试",
    "IDEMPOTENCY_IN_PROGRESS": "请求正在处理中，请稍后查询结果",
    "ORDER_STATUS_CONFLICT": "当前订单状态不允许该操作，请刷新后重试",
    "BUSINESS_RULE_VIOLATION": "当前订单不满足业务规则，无法办理",
    "CONFIRMATION_REQUIRED": "确认信息已失效，请重新确认",
    "SERVICE_TOKEN_NOT_CONFIGURED": "服务间鉴权未配置，请联系管理员",
    "SERVICE_UNAVAILABLE": "Java 权威层暂时不可用，请稍后重试",
    "INVALID_RESPONSE": "Java 权威层返回了无法解析的响应",
}


class JavaApiError(RuntimeError):
    """Java 返回的业务/协议错误。

    status_code 为 HTTP 状态码；网络层失败使用 0。
    retriable 只描述“是否可以安全重试同一请求”；写操作一律为 False。
    """

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str = "",
        *,
        retriable: bool = False,
    ):
        self.status_code = status_code
        self.code = code or f"HTTP_{status_code}"
        self.message = message or ""
        self.retriable = retriable
        mapped = USER_MESSAGES.get(self.code) or ""
        # 业务规则/参数错误的 Java errorMsg 更具体（如"超过退款时效"），
        # 优先透出它；其余错误用稳定话术，避免暴露内部细节。
        if self.code in {"BUSINESS_RULE_VIOLATION", "INVALID_PARAM"} and self.message:
            self.user_message = self.message
        else:
            self.user_message = mapped or self.message or "Java 权威层调用失败"
        super().__init__(
            f"Java API error {status_code} {self.code}: {self.user_message}"
        )

    def to_dict(self) -> dict:
        return {
            "error": self.code,
            "status_code": self.status_code,
            "message": self.user_message,
            "retriable": self.retriable,
        }


class JavaUnavailableError(JavaApiError):
    """网络超时/连接失败。写操作不得盲目重试。"""

    def __init__(self, message: str = ""):
        super().__init__(
            0,
            "SERVICE_UNAVAILABLE",
            message or "Java 权威层暂不可用",
            retriable=False,
        )
