-- 机会点预测明细（源系统同步）
CREATE TABLE ods.ods_opp_fcst (
  opp_id VARCHAR(32),
  fcst_month VARCHAR(6),
  fcst_amt DECIMAL(20,2),
  fcst_qty DECIMAL(20,2),
  fcst_version INTEGER,
  fcst_date DATE,
  del_flag CHAR(1)
);
COMMENT ON TABLE ods.ods_opp_fcst IS '机会点预测明细表';
