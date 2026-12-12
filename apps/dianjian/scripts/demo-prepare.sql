-- ============================================================
-- 演示数据准备（仅本地 / 演示环境使用，不要在生产执行）
--
-- 前置：
--   1. 用手机号登录一次 dianjian，创建 tb_user；
--   2. 通过秒杀接口创建一条订单（默认 status=1 未支付）；
--   3. 按需修改下面的 @demo_phone。
--
-- 用法：
--   mysql -uroot -p dianjian < scripts/demo-prepare.sql
--
-- 作用：
--   - 把该用户最新一条未支付订单置为已支付（status=2, pay_time=NOW()）；
--   - 补充券金额，避免退款金额为 0；
--   - 补一条物流记录，供 Agent get_logistics 使用。
-- ============================================================

SET @demo_phone = '13900000001';

SET @demo_user_id = (
    SELECT id FROM tb_user WHERE phone = @demo_phone LIMIT 1
);

-- 若用户还没有订单，插入一条已支付演示订单（固定 ID，仅演示用）。
-- 若已有同券订单（uk_user_voucher），INSERT IGNORE 跳过，不重置已退款/已取消订单。
INSERT IGNORE INTO tb_voucher_order
    (id, user_id, voucher_id, pay_type, status, create_time, pay_time)
SELECT 900000000001, @demo_user_id, 1, 1, 2, NOW(), NOW()
 WHERE @demo_user_id IS NOT NULL;

-- 已有其他订单时，把最新一条未支付订单置为已支付。
UPDATE tb_voucher_order
   SET status = 2,
       pay_time = COALESCE(pay_time, NOW())
 WHERE user_id = @demo_user_id
   AND status = 1;

SET @demo_order_id = (
    SELECT id
      FROM tb_voucher_order
     WHERE user_id = @demo_user_id
     ORDER BY create_time DESC
     LIMIT 1
);

-- 券金额兜底：退款金额取 tb_voucher.pay_value（单位：分）。
UPDATE tb_voucher
   SET pay_value = COALESCE(pay_value, 29900)
 WHERE id = (
     SELECT voucher_id FROM tb_voucher_order WHERE id = @demo_order_id
 );

-- 只有未支付订单才置为已支付；已支付/已核销/已退款订单不动。
UPDATE tb_voucher_order
   SET status = 2,
       pay_time = NOW()
 WHERE id = @demo_order_id
   AND status = 1;

-- 物流记录幂等写入（uk_order 唯一索引）。
INSERT INTO tb_order_logistics
    (order_id, carrier, tracking_no, status, promised_date)
VALUES
    (@demo_order_id, 'SF', CONCAT('SF', @demo_order_id),
     'IN_TRANSIT', DATE_ADD(CURDATE(), INTERVAL 2 DAY))
ON DUPLICATE KEY UPDATE
    carrier = VALUES(carrier),
    tracking_no = VALUES(tracking_no),
    status = VALUES(status),
    promised_date = VALUES(promised_date);

SELECT @demo_user_id AS demo_user_id,
       @demo_order_id AS demo_order_id,
       (SELECT status FROM tb_voucher_order WHERE id = @demo_order_id) AS order_status;
