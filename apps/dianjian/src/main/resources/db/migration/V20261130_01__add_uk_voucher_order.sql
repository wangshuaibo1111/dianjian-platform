-- 秒杀订单唯一索引：同一用户同一张券只能有一条订单。
--
-- 这是“一人一单”的最终防线：
--   - Redis Set 可能因为重启/淘汰丢失；
--   - 应用层 count 查询在并发下可能同时通过；
--   - 数据库唯一索引不会漏。
--
-- 执行前先检查重复数据；如果有重复，先人工处理，不要自动删除：
--
-- SELECT user_id, voucher_id, COUNT(*) AS cnt
-- FROM tb_voucher_order
-- GROUP BY user_id, voucher_id
-- HAVING cnt > 1;
--
-- 注意：不要直接修改历史文件 src/main/resources/db/dianjian.sql，
--       新增变更统一放在 db/migration/ 下，按文件名顺序执行。

ALTER TABLE tb_voucher_order
    ADD UNIQUE KEY uk_user_voucher (user_id, voucher_id);
