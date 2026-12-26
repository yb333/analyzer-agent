CREATE TABLE dws.dim_customer (
  cust_id VARCHAR(64) NOT NULL,
  cust_name VARCHAR(128),
  cust_type VARCHAR(8),
  region_id VARCHAR(16),
  manager_id VARCHAR(32),
  etl_time TIMESTAMP,
  CONSTRAINT pk_dim_customer PRIMARY KEY (cust_id)
)
WITH (orientation=column, compression=low)
DISTRIBUTE BY HASH (cust_id)
;

COMMENT ON TABLE dws.dim_customer IS '客户维表';
COMMENT ON COLUMN dws.dim_customer.cust_id IS '客户ID';
COMMENT ON COLUMN dws.dim_customer.cust_name IS '客户名称';
COMMENT ON COLUMN dws.dim_customer.cust_type IS '客户类型';
COMMENT ON COLUMN dws.dim_customer.region_id IS '区域编码';
COMMENT ON COLUMN dws.dim_customer.manager_id IS '客户经理ID';
COMMENT ON COLUMN dws.dim_customer.etl_time IS '加工时间';
