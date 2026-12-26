CREATE TABLE dws.dwb_opp_approval_d (
  apply_no VARCHAR(32) NOT NULL,
  cust_id VARCHAR(64),
  prod_code VARCHAR(8),
  apply_amt DECIMAL(20,2),
  apply_date DATE,
  approve_status VARCHAR(8),
  approve_status_name VARCHAR(16),
  approve_date DATE,
  opp_id VARCHAR(32),
  approve_user VARCHAR(32),
  data_date DATE NOT NULL,
  etl_time TIMESTAMP,
  CONSTRAINT pk_dwb_opp_approval_d PRIMARY KEY (apply_no, data_date)
)
WITH (orientation=column, compression=low)
DISTRIBUTE BY HASH (apply_no)
PARTITION BY RANGE (data_date) (
  PARTITION p202612 VALUES LESS THAN ('20261219'),
  PARTITION p202701 VALUES LESS THAN ('20270201')
)
;

COMMENT ON TABLE dws.dwb_opp_approval_d IS '机会点审批表';
COMMENT ON COLUMN dws.dwb_opp_approval_d.apply_no IS '审批单号';
COMMENT ON COLUMN dws.dwb_opp_approval_d.cust_id IS '客户ID';
COMMENT ON COLUMN dws.dwb_opp_approval_d.prod_code IS '产品代码';
COMMENT ON COLUMN dws.dwb_opp_approval_d.apply_amt IS '申请金额';
COMMENT ON COLUMN dws.dwb_opp_approval_d.apply_date IS '申请日期';
COMMENT ON COLUMN dws.dwb_opp_approval_d.approve_status IS '审批状态代码';
COMMENT ON COLUMN dws.dwb_opp_approval_d.approve_status_name IS '审批状态';
COMMENT ON COLUMN dws.dwb_opp_approval_d.approve_date IS '审批日期';
COMMENT ON COLUMN dws.dwb_opp_approval_d.opp_id IS '机会点编号';
COMMENT ON COLUMN dws.dwb_opp_approval_d.approve_user IS '审批人';
COMMENT ON COLUMN dws.dwb_opp_approval_d.data_date IS '数据日期';
COMMENT ON COLUMN dws.dwb_opp_approval_d.etl_time IS '加工时间';
