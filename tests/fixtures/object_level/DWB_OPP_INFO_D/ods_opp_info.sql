-- 机会点信息（源系统同步）
CREATE TABLE ods.ods_opp_info (
  opp_id VARCHAR(32),
  opp_name VARCHAR(256),
  cust_id VARCHAR(64),
  prod_code VARCHAR(8),
  opp_amt DECIMAL(20,2),
  stage_code VARCHAR(8),
  status VARCHAR(8),
  manager_id VARCHAR(32),
  apply_no VARCHAR(32),
  expect_date DATE,
  del_flag CHAR(1)
);
COMMENT ON TABLE ods.ods_opp_info IS '机会点信息表';
COMMENT ON COLUMN ods.ods_opp_info.opp_id IS '机会点编号';
COMMENT ON COLUMN ods.ods_opp_info.cust_id IS '客户ID';
COMMENT ON COLUMN ods.ods_opp_info.apply_no IS '来源审批单号';
