-- 客户基本信息（源系统同步）
CREATE TABLE ods.ods_cust_info (
  cust_id VARCHAR(64),
  cust_name VARCHAR(128),
  cust_type VARCHAR(8),
  region_id VARCHAR(16),
  manager_id VARCHAR(32),
  join_date DATE,
  del_flag CHAR(1)
);
COMMENT ON TABLE ods.ods_cust_info IS '客户基本信息表';
COMMENT ON COLUMN ods.ods_cust_info.cust_id IS '客户ID';
COMMENT ON COLUMN ods.ods_cust_info.cust_name IS '客户名称';
COMMENT ON COLUMN ods.ods_cust_info.manager_id IS '客户经理ID';
