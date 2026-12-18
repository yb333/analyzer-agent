CREATE TABLE dws.dwb_cust_asset_d (
  cust_id VARCHAR(64) NOT NULL,
  region_id VARCHAR(16) NOT NULL,
  cust_name VARCHAR(128),
  cust_type VARCHAR(8),
  cust_type_name VARCHAR(16),
  cert_no VARCHAR(32),
  region_name VARCHAR(128),
  region_lvl VARCHAR(8),
  branch_id VARCHAR(32),
  join_date DATE,
  dep_bal_cur DECIMAL(20,2),
  dep_bal_m1 DECIMAL(20,2),
  dep_bal_m3 DECIMAL(20,2),
  dep_bal_m12 DECIMAL(20,2),
  dep_cnt_cur BIGINT,
  dep_cnt_m1 BIGINT,
  dep_cnt_m3 BIGINT,
  dep_cnt_m12 BIGINT,
  dep_txn_cur BIGINT,
  dep_txn_m1 BIGINT,
  dep_txn_m3 BIGINT,
  dep_txn_m12 BIGINT,
  dep_avg_cur DECIMAL(20,2),
  dep_avg_m1 DECIMAL(20,2),
  dep_avg_m3 DECIMAL(20,2),
  dep_avg_m12 DECIMAL(20,2),
  wea_bal_cur DECIMAL(20,2),
  wea_bal_m1 DECIMAL(20,2),
  wea_bal_m3 DECIMAL(20,2),
  wea_bal_m12 DECIMAL(20,2),
  wea_cnt_cur BIGINT,
  wea_cnt_m1 BIGINT,
  wea_cnt_m3 BIGINT,
  wea_cnt_m12 BIGINT,
  wea_txn_cur BIGINT,
  wea_txn_m1 BIGINT,
  wea_txn_m3 BIGINT,
  wea_txn_m12 BIGINT,
  wea_avg_cur DECIMAL(20,2),
  wea_avg_m1 DECIMAL(20,2),
  wea_avg_m3 DECIMAL(20,2),
  wea_avg_m12 DECIMAL(20,2),
  fnd_bal_cur DECIMAL(20,2),
  fnd_bal_m1 DECIMAL(20,2),
  fnd_bal_m3 DECIMAL(20,2),
  fnd_bal_m12 DECIMAL(20,2),
  fnd_cnt_cur BIGINT,
  fnd_cnt_m1 BIGINT,
  fnd_cnt_m3 BIGINT,
  fnd_cnt_m12 BIGINT,
  fnd_txn_cur BIGINT,
  fnd_txn_m1 BIGINT,
  fnd_txn_m3 BIGINT,
  fnd_txn_m12 BIGINT,
  fnd_avg_cur DECIMAL(20,2),
  fnd_avg_m1 DECIMAL(20,2),
  fnd_avg_m3 DECIMAL(20,2),
  fnd_avg_m12 DECIMAL(20,2),
  loa_bal_cur DECIMAL(20,2),
  loa_bal_m1 DECIMAL(20,2),
  loa_bal_m3 DECIMAL(20,2),
  loa_bal_m12 DECIMAL(20,2),
  loa_cnt_cur BIGINT,
  loa_cnt_m1 BIGINT,
  loa_cnt_m3 BIGINT,
  loa_cnt_m12 BIGINT,
  loa_txn_cur BIGINT,
  loa_txn_m1 BIGINT,
  loa_txn_m3 BIGINT,
  loa_txn_m12 BIGINT,
  loa_avg_cur DECIMAL(20,2),
  loa_avg_m1 DECIMAL(20,2),
  loa_avg_m3 DECIMAL(20,2),
  loa_avg_m12 DECIMAL(20,2),
  ins_bal_cur DECIMAL(20,2),
  ins_bal_m1 DECIMAL(20,2),
  ins_bal_m3 DECIMAL(20,2),
  ins_bal_m12 DECIMAL(20,2),
  ins_cnt_cur BIGINT,
  ins_cnt_m1 BIGINT,
  ins_cnt_m3 BIGINT,
  ins_cnt_m12 BIGINT,
  ins_txn_cur BIGINT,
  ins_txn_m1 BIGINT,
  ins_txn_m3 BIGINT,
  ins_txn_m12 BIGINT,
  ins_avg_cur DECIMAL(20,2),
  ins_avg_m1 DECIMAL(20,2),
  ins_avg_m3 DECIMAL(20,2),
  ins_avg_m12 DECIMAL(20,2),
  bon_bal_cur DECIMAL(20,2),
  bon_bal_m1 DECIMAL(20,2),
  bon_bal_m3 DECIMAL(20,2),
  bon_bal_m12 DECIMAL(20,2),
  bon_cnt_cur BIGINT,
  bon_cnt_m1 BIGINT,
  bon_cnt_m3 BIGINT,
  bon_cnt_m12 BIGINT,
  bon_txn_cur BIGINT,
  bon_txn_m1 BIGINT,
  bon_txn_m3 BIGINT,
  bon_txn_m12 BIGINT,
  bon_avg_cur DECIMAL(20,2),
  bon_avg_m1 DECIMAL(20,2),
  bon_avg_m3 DECIMAL(20,2),
  bon_avg_m12 DECIMAL(20,2),
  is_hold_dep CHAR(1),
  is_hold_wea CHAR(1),
  is_hold_fnd CHAR(1),
  is_hold_loa CHAR(1),
  is_hold_ins CHAR(1),
  is_hold_bon CHAR(1),
  is_hold_dep_12m CHAR(1),
  is_hold_wea_12m CHAR(1),
  is_hold_fnd_12m CHAR(1),
  is_hold_loa_12m CHAR(1),
  is_hold_ins_12m CHAR(1),
  is_hold_bon_12m CHAR(1),
  cust_lvl VARCHAR(2),
  is_risk_cust CHAR(1),
  first_txn_date DATE,
  last_txn_date DATE,
  bal_rank_in_region INTEGER,
  contact_phone VARCHAR(128),
  acct_cnt BIGINT,
  tot_bal DECIMAL(20,2),
  overdue_loa_bal DECIMAL(20,2),
  data_date DATE NOT NULL,
  etl_cycle VARCHAR(16),
  etl_time TIMESTAMP,
  data_src VARCHAR(32),
  del_flag CHAR(1),
  CONSTRAINT pk_dwb_cust_asset_d PRIMARY KEY (cust_id, data_date),
  CONSTRAINT uk_cust_asset_cert UNIQUE (cert_no, data_date)
)
WITH (orientation=column, compression=low)
DISTRIBUTE BY HASH (cust_id)
PARTITION BY RANGE (data_date) (
  PARTITION p202612 VALUES LESS THAN ('20261219'),
  PARTITION p202701 VALUES LESS THAN ('20270201')
)
;

COMMENT ON TABLE dws.dwb_cust_asset_d IS '客户资产日表';
COMMENT ON COLUMN dws.dwb_cust_asset_d.cust_id IS '客户ID';
COMMENT ON COLUMN dws.dwb_cust_asset_d.region_id IS '区域编码';
COMMENT ON COLUMN dws.dwb_cust_asset_d.cust_name IS '客户名称';
COMMENT ON COLUMN dws.dwb_cust_asset_d.cust_type IS '客户类型';
COMMENT ON COLUMN dws.dwb_cust_asset_d.cust_type_name IS '客户类型名称';
COMMENT ON COLUMN dws.dwb_cust_asset_d.cert_no IS '证件号码';
COMMENT ON COLUMN dws.dwb_cust_asset_d.region_name IS '区域名称';
COMMENT ON COLUMN dws.dwb_cust_asset_d.region_lvl IS '区域层级';
COMMENT ON COLUMN dws.dwb_cust_asset_d.branch_id IS '归属机构编码';
COMMENT ON COLUMN dws.dwb_cust_asset_d.join_date IS '开户日期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.dep_bal_cur IS '存款余额-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.dep_bal_m1 IS '存款余额-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.dep_bal_m3 IS '存款余额-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.dep_bal_m12 IS '存款余额-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.dep_cnt_cur IS '存款账户数-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.dep_cnt_m1 IS '存款账户数-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.dep_cnt_m3 IS '存款账户数-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.dep_cnt_m12 IS '存款账户数-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.dep_txn_cur IS '存款交易笔数-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.dep_txn_m1 IS '存款交易笔数-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.dep_txn_m3 IS '存款交易笔数-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.dep_txn_m12 IS '存款交易笔数-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.dep_avg_cur IS '存款户均余额-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.dep_avg_m1 IS '存款户均余额-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.dep_avg_m3 IS '存款户均余额-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.dep_avg_m12 IS '存款户均余额-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.wea_bal_cur IS '理财余额-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.wea_bal_m1 IS '理财余额-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.wea_bal_m3 IS '理财余额-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.wea_bal_m12 IS '理财余额-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.wea_cnt_cur IS '理财账户数-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.wea_cnt_m1 IS '理财账户数-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.wea_cnt_m3 IS '理财账户数-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.wea_cnt_m12 IS '理财账户数-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.wea_txn_cur IS '理财交易笔数-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.wea_txn_m1 IS '理财交易笔数-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.wea_txn_m3 IS '理财交易笔数-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.wea_txn_m12 IS '理财交易笔数-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.wea_avg_cur IS '理财户均余额-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.wea_avg_m1 IS '理财户均余额-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.wea_avg_m3 IS '理财户均余额-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.wea_avg_m12 IS '理财户均余额-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.fnd_bal_cur IS '基金余额-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.fnd_bal_m1 IS '基金余额-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.fnd_bal_m3 IS '基金余额-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.fnd_bal_m12 IS '基金余额-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.fnd_cnt_cur IS '基金账户数-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.fnd_cnt_m1 IS '基金账户数-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.fnd_cnt_m3 IS '基金账户数-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.fnd_cnt_m12 IS '基金账户数-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.fnd_txn_cur IS '基金交易笔数-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.fnd_txn_m1 IS '基金交易笔数-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.fnd_txn_m3 IS '基金交易笔数-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.fnd_txn_m12 IS '基金交易笔数-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.fnd_avg_cur IS '基金户均余额-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.fnd_avg_m1 IS '基金户均余额-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.fnd_avg_m3 IS '基金户均余额-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.fnd_avg_m12 IS '基金户均余额-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.loa_bal_cur IS '贷款余额-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.loa_bal_m1 IS '贷款余额-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.loa_bal_m3 IS '贷款余额-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.loa_bal_m12 IS '贷款余额-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.loa_cnt_cur IS '贷款账户数-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.loa_cnt_m1 IS '贷款账户数-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.loa_cnt_m3 IS '贷款账户数-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.loa_cnt_m12 IS '贷款账户数-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.loa_txn_cur IS '贷款交易笔数-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.loa_txn_m1 IS '贷款交易笔数-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.loa_txn_m3 IS '贷款交易笔数-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.loa_txn_m12 IS '贷款交易笔数-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.loa_avg_cur IS '贷款户均余额-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.loa_avg_m1 IS '贷款户均余额-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.loa_avg_m3 IS '贷款户均余额-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.loa_avg_m12 IS '贷款户均余额-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.ins_bal_cur IS '保险余额-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.ins_bal_m1 IS '保险余额-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.ins_bal_m3 IS '保险余额-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.ins_bal_m12 IS '保险余额-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.ins_cnt_cur IS '保险账户数-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.ins_cnt_m1 IS '保险账户数-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.ins_cnt_m3 IS '保险账户数-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.ins_cnt_m12 IS '保险账户数-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.ins_txn_cur IS '保险交易笔数-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.ins_txn_m1 IS '保险交易笔数-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.ins_txn_m3 IS '保险交易笔数-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.ins_txn_m12 IS '保险交易笔数-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.ins_avg_cur IS '保险户均余额-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.ins_avg_m1 IS '保险户均余额-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.ins_avg_m3 IS '保险户均余额-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.ins_avg_m12 IS '保险户均余额-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.bon_bal_cur IS '债券余额-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.bon_bal_m1 IS '债券余额-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.bon_bal_m3 IS '债券余额-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.bon_bal_m12 IS '债券余额-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.bon_cnt_cur IS '债券账户数-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.bon_cnt_m1 IS '债券账户数-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.bon_cnt_m3 IS '债券账户数-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.bon_cnt_m12 IS '债券账户数-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.bon_txn_cur IS '债券交易笔数-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.bon_txn_m1 IS '债券交易笔数-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.bon_txn_m3 IS '债券交易笔数-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.bon_txn_m12 IS '债券交易笔数-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.bon_avg_cur IS '债券户均余额-当期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.bon_avg_m1 IS '债券户均余额-近1月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.bon_avg_m3 IS '债券户均余额-近3月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.bon_avg_m12 IS '债券户均余额-近12月日均';
COMMENT ON COLUMN dws.dwb_cust_asset_d.is_hold_dep IS '是否持有存款';
COMMENT ON COLUMN dws.dwb_cust_asset_d.is_hold_wea IS '是否持有理财';
COMMENT ON COLUMN dws.dwb_cust_asset_d.is_hold_fnd IS '是否持有基金';
COMMENT ON COLUMN dws.dwb_cust_asset_d.is_hold_loa IS '是否持有贷款';
COMMENT ON COLUMN dws.dwb_cust_asset_d.is_hold_ins IS '是否持有保险';
COMMENT ON COLUMN dws.dwb_cust_asset_d.is_hold_bon IS '是否持有债券';
COMMENT ON COLUMN dws.dwb_cust_asset_d.is_hold_dep_12m IS '近12月是否持有存款';
COMMENT ON COLUMN dws.dwb_cust_asset_d.is_hold_wea_12m IS '近12月是否持有理财';
COMMENT ON COLUMN dws.dwb_cust_asset_d.is_hold_fnd_12m IS '近12月是否持有基金';
COMMENT ON COLUMN dws.dwb_cust_asset_d.is_hold_loa_12m IS '近12月是否持有贷款';
COMMENT ON COLUMN dws.dwb_cust_asset_d.is_hold_ins_12m IS '近12月是否持有保险';
COMMENT ON COLUMN dws.dwb_cust_asset_d.is_hold_bon_12m IS '近12月是否持有债券';
COMMENT ON COLUMN dws.dwb_cust_asset_d.cust_lvl IS '客户等级';
COMMENT ON COLUMN dws.dwb_cust_asset_d.is_risk_cust IS '是否风险客户';
COMMENT ON COLUMN dws.dwb_cust_asset_d.first_txn_date IS '首次交易日期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.last_txn_date IS '最近交易日期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.bal_rank_in_region IS '区域内余额排名';
COMMENT ON COLUMN dws.dwb_cust_asset_d.contact_phone IS '联系电话';
COMMENT ON COLUMN dws.dwb_cust_asset_d.acct_cnt IS '账户总数';
COMMENT ON COLUMN dws.dwb_cust_asset_d.tot_bal IS '总余额';
COMMENT ON COLUMN dws.dwb_cust_asset_d.overdue_loa_bal IS '逾期30天以上贷款余额';
COMMENT ON COLUMN dws.dwb_cust_asset_d.data_date IS '数据日期';
COMMENT ON COLUMN dws.dwb_cust_asset_d.etl_cycle IS '加工批次';
COMMENT ON COLUMN dws.dwb_cust_asset_d.etl_time IS '加工时间';
COMMENT ON COLUMN dws.dwb_cust_asset_d.data_src IS '数据来源系统';
COMMENT ON COLUMN dws.dwb_cust_asset_d.del_flag IS '删除标志';
