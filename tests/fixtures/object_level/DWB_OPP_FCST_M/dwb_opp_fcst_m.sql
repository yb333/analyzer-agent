CREATE TABLE dws.dwb_opp_fcst_m (
  opp_id VARCHAR(32) NOT NULL,
  fcst_month VARCHAR(6) NOT NULL,
  fcst_amt DECIMAL(20,2),
  fcst_qty DECIMAL(20,2),
  fcst_version INTEGER,
  fcst_date DATE,
  data_date DATE NOT NULL,
  etl_time TIMESTAMP,
  CONSTRAINT pk_dwb_opp_fcst_m PRIMARY KEY (opp_id, fcst_month, data_date)
)
WITH (orientation=column, compression=low)
DISTRIBUTE BY HASH (opp_id)
PARTITION BY RANGE (data_date) (
  PARTITION p202612 VALUES LESS THAN ('20261219'),
  PARTITION p202701 VALUES LESS THAN ('20270201')
)
;

COMMENT ON TABLE dws.dwb_opp_fcst_m IS '机会点预测月表';
COMMENT ON COLUMN dws.dwb_opp_fcst_m.opp_id IS '机会点编号';
COMMENT ON COLUMN dws.dwb_opp_fcst_m.fcst_month IS '预测月份';
COMMENT ON COLUMN dws.dwb_opp_fcst_m.fcst_amt IS '预测金额';
COMMENT ON COLUMN dws.dwb_opp_fcst_m.fcst_qty IS '预测数量';
COMMENT ON COLUMN dws.dwb_opp_fcst_m.fcst_version IS '预测版本';
COMMENT ON COLUMN dws.dwb_opp_fcst_m.fcst_date IS '预测日期';
COMMENT ON COLUMN dws.dwb_opp_fcst_m.data_date IS '数据日期';
COMMENT ON COLUMN dws.dwb_opp_fcst_m.etl_time IS '加工时间';
