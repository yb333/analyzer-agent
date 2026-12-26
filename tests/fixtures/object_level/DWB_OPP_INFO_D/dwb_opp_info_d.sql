CREATE TABLE dws.dwb_opp_info_d (
  opp_id VARCHAR(32) NOT NULL,
  opp_name VARCHAR(256),
  cust_id VARCHAR(64) NOT NULL,
  cust_name VARCHAR(128),
  prod_code VARCHAR(8),
  opp_amt DECIMAL(20,2),
  stage_code VARCHAR(8),
  stage_name VARCHAR(32),
  status_name VARCHAR(16),
  manager_id VARCHAR(32),
  apply_no VARCHAR(32),
  expect_date DATE,
  data_date DATE NOT NULL,
  etl_time TIMESTAMP,
  CONSTRAINT pk_dwb_opp_info_d PRIMARY KEY (opp_id, data_date)
)
WITH (orientation=column, compression=low)
DISTRIBUTE BY HASH (opp_id)
PARTITION BY RANGE (data_date) (
  PARTITION p202612 VALUES LESS THAN ('20261219'),
  PARTITION p202701 VALUES LESS THAN ('20270201')
)
;

COMMENT ON TABLE dws.dwb_opp_info_d IS '机会点信息日表';
COMMENT ON COLUMN dws.dwb_opp_info_d.opp_id IS '机会点编号';
COMMENT ON COLUMN dws.dwb_opp_info_d.opp_name IS '机会点名称';
COMMENT ON COLUMN dws.dwb_opp_info_d.cust_id IS '客户ID';
COMMENT ON COLUMN dws.dwb_opp_info_d.cust_name IS '客户名称';
COMMENT ON COLUMN dws.dwb_opp_info_d.prod_code IS '产品代码';
COMMENT ON COLUMN dws.dwb_opp_info_d.opp_amt IS '机会点金额';
COMMENT ON COLUMN dws.dwb_opp_info_d.stage_code IS '阶段代码';
COMMENT ON COLUMN dws.dwb_opp_info_d.stage_name IS '阶段名称';
COMMENT ON COLUMN dws.dwb_opp_info_d.status_name IS '状态';
COMMENT ON COLUMN dws.dwb_opp_info_d.manager_id IS '客户经理ID';
COMMENT ON COLUMN dws.dwb_opp_info_d.apply_no IS '来源审批单号';
COMMENT ON COLUMN dws.dwb_opp_info_d.expect_date IS '预计成交日期';
COMMENT ON COLUMN dws.dwb_opp_info_d.data_date IS '数据日期';
COMMENT ON COLUMN dws.dwb_opp_info_d.etl_time IS '加工时间';
