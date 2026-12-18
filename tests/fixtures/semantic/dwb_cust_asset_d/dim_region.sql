-- 区域维表
CREATE TABLE ods.dim_region (
  region_id VARCHAR(16) NOT NULL,
  region_name VARCHAR(128),
  region_lvl VARCHAR(8),
  CONSTRAINT pk_dim_region PRIMARY KEY (region_id)
);
COMMENT ON TABLE ods.dim_region IS '区域维表';
COMMENT ON COLUMN ods.dim_region.region_id IS '区域编码';
COMMENT ON COLUMN ods.dim_region.region_name IS '区域名称';
