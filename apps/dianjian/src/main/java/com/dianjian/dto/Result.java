package com.dianjian.dto;

import lombok.AllArgsConstructor;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.List;

@Data
@NoArgsConstructor
@AllArgsConstructor
public class Result {
    private Boolean success;
    private String errorMsg;
    private Object data;
    private Long total;
    /**
     * 业务错误码，仅失败时返回。
     * 面向 Agent 的接口用它携带 ORDER_NOT_FOUND / IDEMPOTENCY_CONFLICT 之类的机器可读原因，
     * 未设置时为 null，Jackson 全局 non_null 配置下不会出现在既有接口的响应里。
     */
    private String code;

    public static Result ok(){
        return new Result(true, null, null, null, null);
    }
    public static Result ok(Object data){
        return new Result(true, null, data, null, null);
    }
    public static Result ok(List<?> data, Long total){
        return new Result(true, null, data, total, null);
    }
    public static Result fail(String errorMsg){
        return new Result(false, errorMsg, null, null, null);
    }
    public static Result fail(String code, String errorMsg){
        return new Result(false, errorMsg, null, null, code);
    }
}
