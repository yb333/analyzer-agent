-- targeted 脚本：dws.dwb_cust_asset_d
-- 方言：dws｜范围：全表｜生成时间：2026-12-18 18:03:20
-- 逐条执行（每条都是单条 SELECT，只读聚合）；结果按语句编号转录到结果文件
-- 转录要求：columns 填结果列名，rows 填原始行（每行一个列表），不要加工、不要推算

-- [R001] 引用完整性：cust_id 在 ods.ods_cust_info_di 里找不到的行数（orphan_cnt）
SELECT COUNT(*) AS orphan_cnt
FROM (SELECT cust_id FROM dws.dwb_cust_asset_d) t
LEFT JOIN ods.ods_cust_info_di r ON t.cust_id = r.cust_id
WHERE r.cust_id IS NULL;

-- [R001b] 基数：ods.ods_cust_info_di.cust_id 是否唯一（ref_key_distinct 应等于 ref_rows）
SELECT COUNT(*) AS ref_rows, COUNT(DISTINCT cust_id) AS ref_key_distinct
FROM ods.ods_cust_info_di r;

-- [R002] 引用完整性：region_id 在 ods.dim_region 里找不到的行数（orphan_cnt）
SELECT COUNT(*) AS orphan_cnt
FROM (SELECT region_id FROM dws.dwb_cust_asset_d) t
LEFT JOIN ods.dim_region r ON t.region_id = r.region_id
WHERE r.region_id IS NULL;

-- [R002b] 基数：ods.dim_region.region_id 是否唯一（ref_key_distinct 应等于 ref_rows）
SELECT COUNT(*) AS ref_rows, COUNT(DISTINCT region_id) AS ref_key_distinct
FROM ods.dim_region r;
