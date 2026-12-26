-- 机会点审批申请（源系统同步；通过后回写机会点编号）
CREATE TABLE ods.ods_opp_apply (
  apply_no VARCHAR(32),
  cust_id VARCHAR(64),
  prod_code VARCHAR(8),
  apply_amt DECIMAL(20,2),
  apply_date DATE,
  approve_status VARCHAR(8),
  approve_date DATE,
  opp_id VARCHAR(32),
  approve_user VARCHAR(32)
);
COMMENT ON TABLE ods.ods_opp_apply IS '机会点审批申请表';
COMMENT ON COLUMN ods.ods_opp_apply.opp_id IS '转成的机会点编号';
