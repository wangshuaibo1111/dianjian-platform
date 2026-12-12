-- 关注关系唯一索引：同一用户不能重复关注同一个人。
--
-- 执行前先检查重复数据；如果有重复，先人工处理，不要自动删除：
--
-- SELECT user_id, follow_user_id, COUNT(*) AS cnt
-- FROM tb_follow
-- GROUP BY user_id, follow_user_id
-- HAVING cnt > 1;
--
-- 这是关注幂等的最终防线：
--   应用层先查后插只能挡住大部分重复；
--   并发下仍可能同时通过，唯一索引保证不会出现第二条。

ALTER TABLE tb_follow
    ADD UNIQUE KEY uk_user_follow (user_id, follow_user_id);
