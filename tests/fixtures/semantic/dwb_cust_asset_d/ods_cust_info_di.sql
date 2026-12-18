-- 客户基本信息（源系统同步，列级主键写法）
CREATE TABLE ods.ods_cust_info_di (
  cust_id VARCHAR(64) NOT NULL PRIMARY KEY,
  cust_name VARCHAR(128),
  cust_type VARCHAR(8),
  cert_no VARCHAR(32) NOT NULL UNIQUE,
  region_id VARCHAR(16),
  branch_id VARCHAR(32),
  join_date DATE
);
COMMENT ON TABLE ods.ods_cust_info_di IS '客户基本信息表';
COMMENT ON COLUMN ods.ods_cust_info_di.cust_id IS '客户ID';
COMMENT ON COLUMN ods.ods_cust_info_di.cust_name IS '客户名称';
COMMENT ON COLUMN ods.ods_cust_info_di.cert_no IS '证件号码';
