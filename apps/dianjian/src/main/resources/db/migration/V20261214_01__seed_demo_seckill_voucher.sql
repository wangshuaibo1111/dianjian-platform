-- 演示用秒杀券：让全新数据库也能完整走一遍“抢购 → 订单 → 售后”。
-- 应用启动时 SeckillStockInitializer 会把 DB 库存补到 Redis（key 不存在才写）。
INSERT INTO tb_voucher
    (id, shop_id, title, sub_title, rules, pay_value, actual_value, type, status, create_time, update_time)
VALUES
    (900000000001, 1, '店见·双人餐秒杀券', '限时秒杀', '到店出示核销', 9900, 15000, 1, 1, NOW(), NOW())
ON DUPLICATE KEY UPDATE
    title = VALUES(title), sub_title = VALUES(sub_title), rules = VALUES(rules),
    pay_value = VALUES(pay_value), actual_value = VALUES(actual_value), type = VALUES(type), status = 1;

INSERT INTO tb_seckill_voucher
    (voucher_id, stock, begin_time, end_time, create_time, update_time)
VALUES
    (900000000001, 200, '2026-01-01 00:00:00', '2027-12-31 23:59:59', NOW(), NOW())
ON DUPLICATE KEY UPDATE
    stock = VALUES(stock), begin_time = VALUES(begin_time), end_time = VALUES(end_time);
