-- Agent 权威层（项目三）所需表结构。
--
-- 背景：AI Agent 只负责理解与提案，退款的最终校验与落库必须由本服务完成。
-- 这里新增 4 张表，均与现有 tb_voucher_order 联动，不改动已有表结构。
--
-- 执行方式：
--   mysql -uroot -p dianjian < src/main/resources/db/migration/V20261207_01__add_agent_authority_layer.sql
--
-- 与 CLAUDE.md 的约定一致：不修改历史 dianjian.sql，新增变更统一放在 migration 下。

-- ----------------------------
-- 1. Agent 退款单
-- ----------------------------
CREATE TABLE IF NOT EXISTS `tb_agent_refund` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT COMMENT '退款单号',
  `order_id` bigint(20) NOT NULL COMMENT '关联的订单号 tb_voucher_order.id',
  `user_id` bigint(20) NOT NULL COMMENT '下单用户，用于归属校验',
  `reason_code` varchar(32) NOT NULL COMMENT '退款原因码：NO_REASON/QUALITY_ISSUE/WRONG_ITEM/LOGISTICS_DAMAGE/OTHER',
  `reason_text` varchar(255) DEFAULT NULL COMMENT '用户补充说明',
  `amount` bigint(20) NOT NULL DEFAULT 0 COMMENT '退款金额（分）',
  `status` varchar(20) NOT NULL COMMENT 'REFUNDING：退款中；REFUNDED：已退款；REJECTED：已拒绝',
  `active_flag` tinyint(1) DEFAULT 1 COMMENT '1=进行中，NULL=已结束。配合唯一索引保证一单同时只有一个进行中的退款',
  `idempotency_key` varchar(64) DEFAULT NULL COMMENT '提交时的幂等键，冗余保存便于排查',
  `created_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `updated_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  -- MySQL 唯一索引允许出现多行 NULL，因此：
  --   同一订单最多 1 行 active_flag=1（进行中），历史退款行 active_flag=NULL 可无限多。
  -- 这是"一单只能有一个进行中退款"的数据库最终防线，应用层 SELECT ... FOR UPDATE 只是第一道。
  UNIQUE KEY `uk_order_active` (`order_id`, `active_flag`),
  UNIQUE KEY `uk_refund_idem` (`idempotency_key`),
  KEY `idx_user_order` (`user_id`, `order_id`),
  KEY `idx_status_created` (`status`, `created_at`)
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_general_ci
  COMMENT = 'Agent 退款单（权威状态以本表为准）';

-- ----------------------------
-- 2. 幂等记录
-- ----------------------------
CREATE TABLE IF NOT EXISTS `tb_agent_idempotency` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT COMMENT '主键',
  `idempotency_key` varchar(64) NOT NULL COMMENT '客户端生成的幂等键（X-Idempotency-Key）',
  `scope` varchar(32) NOT NULL COMMENT '操作域：SUBMIT_REFUND / CANCEL_ORDER',
  `user_id` bigint(20) NOT NULL COMMENT '发起用户',
  `request_hash` varchar(64) NOT NULL COMMENT '请求体指纹，同键不同体视为冲突',
  `response_json` text COMMENT '首次执行的响应，重复请求原样返回',
  `created_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_key_scope` (`scope`, `idempotency_key`),
  KEY `idx_created_at` (`created_at`)
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_general_ci
  COMMENT = 'Agent 写操作幂等表：唯一索引保证同一 key 只执行一次';

-- ----------------------------
-- 3. 审计日志
-- ----------------------------
CREATE TABLE IF NOT EXISTS `tb_agent_audit_log` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT COMMENT '主键',
  `trace_id` varchar(64) DEFAULT NULL COMMENT '链路追踪 ID，与 Agent 侧共用',
  `user_id` bigint(20) DEFAULT NULL COMMENT '操作人',
  `order_id` bigint(20) DEFAULT NULL COMMENT '涉及订单',
  `action` varchar(32) NOT NULL COMMENT '动作：QUERY_ORDER/SUBMIT_REFUND/CANCEL_ORDER/QUERY_REFUND/QUERY_LOGISTICS/REFUND_COMPLETED',
  `params` varchar(1000) DEFAULT NULL COMMENT '入参摘要（不含敏感信息）',
  `result` varchar(32) NOT NULL COMMENT 'SUCCESS / REJECTED',
  `detail` varchar(500) DEFAULT NULL COMMENT '失败原因或结果说明',
  `created_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '发生时间',
  PRIMARY KEY (`id`),
  KEY `idx_order` (`order_id`),
  KEY `idx_user_created` (`user_id`, `created_at`),
  KEY `idx_trace` (`trace_id`)
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_general_ci
  COMMENT = 'Agent 操作审计：谁、何时、对哪个订单、做了什么、结果如何';

-- ----------------------------
-- 4. 物流信息（项目一原本没有物流概念，这里补最小实现）
-- ----------------------------
CREATE TABLE IF NOT EXISTS `tb_order_logistics` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT COMMENT '主键',
  `order_id` bigint(20) NOT NULL COMMENT '关联订单',
  `carrier` varchar(32) NOT NULL COMMENT '承运商，如 顺丰',
  `tracking_no` varchar(64) NOT NULL COMMENT '运单号',
  `status` varchar(20) NOT NULL COMMENT 'CREATED/SHIPPED/IN_TRANSIT/DELIVERED',
  `promised_date` date DEFAULT NULL COMMENT '承诺送达日期',
  `updated_at` timestamp NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_order` (`order_id`)
) ENGINE = InnoDB CHARACTER SET = utf8mb4 COLLATE = utf8mb4_general_ci
  COMMENT = '订单物流信息（Agent 查询工具 get_logistics 的数据来源）';
