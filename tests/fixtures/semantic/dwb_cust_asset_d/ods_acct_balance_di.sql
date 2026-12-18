-- 账户余额日增量（源系统同步，无主键声明）
CREATE TABLE ods.ods_acct_balance_di (
  acct_id VARCHAR(32),
  cust_id VARCHAR(64),
  prod_code VARCHAR(8),
  balance DECIMAL(20,2),
  stat_cycle VARCHAR(8),
  acct_date DATE,
  first_txn_date DATE,
  last_txn_date DATE,
  risk_flag CHAR(1),
  overdue_days INTEGER,
  mobile VARCHAR(128),
  home_phone VARCHAR(128),
  del_flag CHAR(1)
);
COMMENT ON TABLE ods.ods_acct_balance_di IS '账户余额日增量表';
COMMENT ON COLUMN ods.ods_acct_balance_di.acct_id IS '账户ID';
COMMENT ON COLUMN ods.ods_acct_balance_di.cust_id IS '客户ID';
COMMENT ON COLUMN ods.ods_acct_balance_di.balance IS '账户余额';
