-- 店见平台角色：管理接口只允许 admin。
-- 现有演示账号：1010 管理员、1012 客服、其余普通用户。
ALTER TABLE tb_user
    ADD COLUMN role varchar(16) NOT NULL DEFAULT 'user' COMMENT 'user/agent/admin';

UPDATE tb_user SET role = 'admin' WHERE phone = '13800138000';
UPDATE tb_user SET role = 'agent' WHERE phone = '13900000002';
