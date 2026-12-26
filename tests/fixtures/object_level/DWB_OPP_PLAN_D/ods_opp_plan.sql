-- 机会点方案（源系统同步；cust_id 是建方案时记下的副本）
CREATE TABLE ods.ods_opp_plan (
  plan_id VARCHAR(32),
  opp_id VARCHAR(32),
  cust_id VARCHAR(64),
  plan_name VARCHAR(256),
  plan_amt DECIMAL(20,2),
  plan_status VARCHAR(8),
  plan_ver INTEGER,
  eff_date DATE,
  del_flag CHAR(1)
);
COMMENT ON TABLE ods.ods_opp_plan IS '机会点方案表';
COMMENT ON COLUMN ods.ods_opp_plan.cust_id IS '客户ID（建方案时的副本）';
