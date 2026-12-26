CREATE TABLE dws.dwb_opp_plan_d (
  plan_id VARCHAR(32) NOT NULL,
  opp_id VARCHAR(32) NOT NULL,
  opp_name VARCHAR(256),
  cust_id VARCHAR(64),
  plan_name VARCHAR(256),
  plan_amt DECIMAL(20,2),
  plan_status_name VARCHAR(16),
  plan_ver INTEGER,
  eff_date DATE,
  data_date DATE NOT NULL,
  etl_time TIMESTAMP,
  CONSTRAINT pk_dwb_opp_plan_d PRIMARY KEY (plan_id, data_date)
)
WITH (orientation=column, compression=low)
DISTRIBUTE BY HASH (plan_id)
PARTITION BY RANGE (data_date) (
  PARTITION p202612 VALUES LESS THAN ('20261219'),
  PARTITION p202701 VALUES LESS THAN ('20270201')
)
;

COMMENT ON TABLE dws.dwb_opp_plan_d IS '机会点方案日表';
COMMENT ON COLUMN dws.dwb_opp_plan_d.plan_id IS '方案ID';
COMMENT ON COLUMN dws.dwb_opp_plan_d.opp_id IS '机会点编号';
COMMENT ON COLUMN dws.dwb_opp_plan_d.opp_name IS '机会点名称';
COMMENT ON COLUMN dws.dwb_opp_plan_d.cust_id IS '客户ID';
COMMENT ON COLUMN dws.dwb_opp_plan_d.plan_name IS '方案名称';
COMMENT ON COLUMN dws.dwb_opp_plan_d.plan_amt IS '方案金额';
COMMENT ON COLUMN dws.dwb_opp_plan_d.plan_status_name IS '方案状态';
COMMENT ON COLUMN dws.dwb_opp_plan_d.plan_ver IS '方案版本';
COMMENT ON COLUMN dws.dwb_opp_plan_d.eff_date IS '生效日期';
COMMENT ON COLUMN dws.dwb_opp_plan_d.data_date IS '数据日期';
COMMENT ON COLUMN dws.dwb_opp_plan_d.etl_time IS '加工时间';
