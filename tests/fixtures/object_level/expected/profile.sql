-- 指向检查脚本：对象级数据验证
-- 生成时间：<T>
-- 这只是清单；逐条执行的文件在同目录的 profile/ 下（每个文件一条语句，可直接交给 dbkit 这类只认单条语句的工具），
-- 条件里的占位符（如 <数据日期>）换成实际值再执行；结果（dbkit 的 JSON 输出，原样存）按编号存成 profile/results/编号.json，
-- 再 --stage log-profile --result-file profile/results 记下

-- [S001] 指向「机会点」的列都能在主表 DWB_OPP_INFO_D 里找到吗（每组指向一行）  默认主张：all(matched_cnt = notnull_cnt)
SELECT 'DWB_OPP_PLAN_D' AS src, 'opp_id' AS col, COUNT(*) AS row_cnt, COUNT(t.opp_id) AS notnull_cnt, COUNT(DISTINCT t.opp_id) AS distinct_cnt, COUNT(h.opp_id) AS matched_cnt, CASE WHEN COUNT(t.opp_id) = 0 THEN 1 ELSE ROUND(COUNT(h.opp_id) * 1.0 / COUNT(t.opp_id), 4) END AS match_rate
FROM (SELECT opp_id, data_date FROM dws.dwb_opp_plan_d WHERE data_date = '<数据日期>') t
LEFT JOIN (SELECT DISTINCT opp_id, data_date FROM dws.dwb_opp_info_d WHERE data_date = '<数据日期>') h
  ON t.opp_id = h.opp_id AND t.data_date = h.data_date
UNION ALL
SELECT 'DWB_OPP_FCST_M' AS src, 'opp_id' AS col, COUNT(*) AS row_cnt, COUNT(t.opp_id) AS notnull_cnt, COUNT(DISTINCT t.opp_id) AS distinct_cnt, COUNT(h.opp_id) AS matched_cnt, CASE WHEN COUNT(t.opp_id) = 0 THEN 1 ELSE ROUND(COUNT(h.opp_id) * 1.0 / COUNT(t.opp_id), 4) END AS match_rate
FROM (SELECT opp_id, data_date FROM dws.dwb_opp_fcst_m WHERE data_date = '<数据日期>') t
LEFT JOIN (SELECT DISTINCT opp_id, data_date FROM dws.dwb_opp_info_d WHERE data_date = '<数据日期>') h
  ON t.opp_id = h.opp_id AND t.data_date = h.data_date
UNION ALL
SELECT 'DWB_OPP_APPROVAL_D' AS src, 'opp_id' AS col, COUNT(*) AS row_cnt, COUNT(t.opp_id) AS notnull_cnt, COUNT(DISTINCT t.opp_id) AS distinct_cnt, COUNT(h.opp_id) AS matched_cnt, CASE WHEN COUNT(t.opp_id) = 0 THEN 1 ELSE ROUND(COUNT(h.opp_id) * 1.0 / COUNT(t.opp_id), 4) END AS match_rate
FROM (SELECT opp_id, data_date FROM dws.dwb_opp_approval_d WHERE data_date = '<数据日期>') t
LEFT JOIN (SELECT DISTINCT opp_id, data_date FROM dws.dwb_opp_info_d WHERE data_date = '<数据日期>') h
  ON t.opp_id = h.opp_id AND t.data_date = h.data_date;

-- [S002] 指向「客户」的列都能在主表 DIM_CUSTOMER 里找到吗（每组指向一行）  默认主张：all(matched_cnt = notnull_cnt)
SELECT 'DWB_OPP_INFO_D' AS src, 'cust_id' AS col, COUNT(*) AS row_cnt, COUNT(t.cust_id) AS notnull_cnt, COUNT(DISTINCT t.cust_id) AS distinct_cnt, COUNT(h.cust_id) AS matched_cnt, CASE WHEN COUNT(t.cust_id) = 0 THEN 1 ELSE ROUND(COUNT(h.cust_id) * 1.0 / COUNT(t.cust_id), 4) END AS match_rate
FROM (SELECT cust_id FROM dws.dwb_opp_info_d WHERE data_date = '<数据日期>') t
LEFT JOIN (SELECT DISTINCT cust_id FROM dws.dim_customer) h
  ON t.cust_id = h.cust_id
UNION ALL
SELECT 'DWB_OPP_PLAN_D' AS src, 'cust_id' AS col, COUNT(*) AS row_cnt, COUNT(t.cust_id) AS notnull_cnt, COUNT(DISTINCT t.cust_id) AS distinct_cnt, COUNT(h.cust_id) AS matched_cnt, CASE WHEN COUNT(t.cust_id) = 0 THEN 1 ELSE ROUND(COUNT(h.cust_id) * 1.0 / COUNT(t.cust_id), 4) END AS match_rate
FROM (SELECT cust_id FROM dws.dwb_opp_plan_d WHERE data_date = '<数据日期>') t
LEFT JOIN (SELECT DISTINCT cust_id FROM dws.dim_customer) h
  ON t.cust_id = h.cust_id
UNION ALL
SELECT 'DWB_OPP_APPROVAL_D' AS src, 'cust_id' AS col, COUNT(*) AS row_cnt, COUNT(t.cust_id) AS notnull_cnt, COUNT(DISTINCT t.cust_id) AS distinct_cnt, COUNT(h.cust_id) AS matched_cnt, CASE WHEN COUNT(t.cust_id) = 0 THEN 1 ELSE ROUND(COUNT(h.cust_id) * 1.0 / COUNT(t.cust_id), 4) END AS match_rate
FROM (SELECT cust_id FROM dws.dwb_opp_approval_d WHERE data_date = '<数据日期>') t
LEFT JOIN (SELECT DISTINCT cust_id FROM dws.dim_customer) h
  ON t.cust_id = h.cust_id;

-- [S003] 指向「审批单」的列都能在主表 DWB_OPP_APPROVAL_D 里找到吗（每组指向一行）  默认主张：all(matched_cnt = notnull_cnt)
SELECT 'DWB_OPP_INFO_D' AS src, 'apply_no' AS col, COUNT(*) AS row_cnt, COUNT(t.apply_no) AS notnull_cnt, COUNT(DISTINCT t.apply_no) AS distinct_cnt, COUNT(h.apply_no) AS matched_cnt, CASE WHEN COUNT(t.apply_no) = 0 THEN 1 ELSE ROUND(COUNT(h.apply_no) * 1.0 / COUNT(t.apply_no), 4) END AS match_rate
FROM (SELECT apply_no, data_date FROM dws.dwb_opp_info_d WHERE data_date = '<数据日期>') t
LEFT JOIN (SELECT DISTINCT apply_no, data_date FROM dws.dwb_opp_approval_d WHERE data_date = '<数据日期>') h
  ON t.apply_no = h.apply_no AND t.data_date = h.data_date;
