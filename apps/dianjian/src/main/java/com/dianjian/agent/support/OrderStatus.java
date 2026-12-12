package com.dianjian.agent.support;

/**
 * 订单状态码。与 {@code tb_voucher_order.status} 字段的注释一一对应。
 *
 * <p>集中定义避免各处写魔法数字；面向 Agent 的接口统一返回英文名，
 * 中文含义留在注释里给读代码的人看。
 */
public final class OrderStatus {

    /** 1 未支付 */
    public static final int UNPAID = 1;
    /** 2 已支付 */
    public static final int PAID = 2;
    /** 3 已核销 */
    public static final int USED = 3;
    /** 4 已取消 */
    public static final int CANCELLED = 4;
    /** 5 退款中 */
    public static final int REFUNDING = 5;
    /** 6 已退款 */
    public static final int REFUNDED = 6;

    private OrderStatus() {
    }

    public static String name(Integer status) {
        if (status == null) {
            return "UNKNOWN";
        }
        switch (status) {
            case UNPAID:
                return "UNPAID";
            case PAID:
                return "PAID";
            case USED:
                return "USED";
            case CANCELLED:
                return "CANCELLED";
            case REFUNDING:
                return "REFUNDING";
            case REFUNDED:
                return "REFUNDED";
            default:
                return "UNKNOWN";
        }
    }
}
