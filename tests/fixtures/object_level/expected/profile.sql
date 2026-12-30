-- 指向检查脚本：对象级数据验证
-- 生成时间：<T>
-- 这只是清单；逐条执行的文件在同目录的 profile/ 下（每个文件一条语句，可直接交给 dbkit 这类只认单条语句的工具），
-- 必带条件里的 <数据日期> 已经换好了（--date 指定的日期；没指定就是各表最新的一个分区），结果（dbkit 的 JSON 输出，原样存）
-- 按编号存成 profile/results/编号.json，再 --stage log-profile --result-file profile/results 记下
-- 数据日期：各表最新分区（要指定就 --stage check --date YYYY-MM-DD 重新起草）

-- [S001] 指向「机会点」的列都能在主表 DWB_OPP_INFO_D 里找到吗（每组指向一行；按 列 = 主表的 to 列 关联）  默认主张：all(matched_cnt = notnull_cnt)
--   DWB_OPP_INFO_D 的必带条件：WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_info_d)
--   DWB_OPP_PLAN_D 的必带条件：WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_plan_d)
--   DWB_OPP_FCST_M 的必带条件：WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_fcst_m)
--   DWB_OPP_APPROVAL_D 的必带条件：WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_approval_d)
SELECT 'DWB_OPP_PLAN_D' AS src, 'opp_id' AS col, 'opp_id' AS to_col, COUNT(*) AS row_cnt, COUNT(t.opp_id) AS notnull_cnt, COUNT(DISTINCT t.opp_id) AS distinct_cnt, COUNT(h.opp_id) AS matched_cnt, CASE WHEN COUNT(t.opp_id) = 0 THEN 1 ELSE ROUND(COUNT(h.opp_id) * 1.0 / COUNT(t.opp_id), 4) END AS match_rate
FROM (SELECT opp_id, data_date FROM dws.dwb_opp_plan_d WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_plan_d)) t
LEFT JOIN (SELECT DISTINCT opp_id, data_date FROM dws.dwb_opp_info_d WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_info_d)) h
  ON t.opp_id = h.opp_id AND t.data_date = h.data_date
UNION ALL
SELECT 'DWB_OPP_FCST_M' AS src, 'opp_id' AS col, 'opp_id' AS to_col, COUNT(*) AS row_cnt, COUNT(t.opp_id) AS notnull_cnt, COUNT(DISTINCT t.opp_id) AS distinct_cnt, COUNT(h.opp_id) AS matched_cnt, CASE WHEN COUNT(t.opp_id) = 0 THEN 1 ELSE ROUND(COUNT(h.opp_id) * 1.0 / COUNT(t.opp_id), 4) END AS match_rate
FROM (SELECT opp_id, data_date FROM dws.dwb_opp_fcst_m WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_fcst_m)) t
LEFT JOIN (SELECT DISTINCT opp_id, data_date FROM dws.dwb_opp_info_d WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_info_d)) h
  ON t.opp_id = h.opp_id AND t.data_date = h.data_date
UNION ALL
SELECT 'DWB_OPP_APPROVAL_D' AS src, 'opp_id' AS col, 'opp_id' AS to_col, COUNT(*) AS row_cnt, COUNT(t.opp_id) AS notnull_cnt, COUNT(DISTINCT t.opp_id) AS distinct_cnt, COUNT(h.opp_id) AS matched_cnt, CASE WHEN COUNT(t.opp_id) = 0 THEN 1 ELSE ROUND(COUNT(h.opp_id) * 1.0 / COUNT(t.opp_id), 4) END AS match_rate
FROM (SELECT opp_id, data_date FROM dws.dwb_opp_approval_d WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_approval_d)) t
LEFT JOIN (SELECT DISTINCT opp_id, data_date FROM dws.dwb_opp_info_d WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_info_d)) h
  ON t.opp_id = h.opp_id AND t.data_date = h.data_date;

-- [S002] 指向「客户」的列都能在主表 DIM_CUSTOMER 里找到吗（每组指向一行；按 列 = 主表的 to 列 关联）  默认主张：all(matched_cnt = notnull_cnt)
--   DWB_OPP_INFO_D 的必带条件：WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_info_d)
--   DWB_OPP_PLAN_D 的必带条件：WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_plan_d)
--   DWB_OPP_APPROVAL_D 的必带条件：WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_approval_d)
SELECT 'DWB_OPP_INFO_D' AS src, 'cust_id' AS col, 'cust_id' AS to_col, COUNT(*) AS row_cnt, COUNT(t.cust_id) AS notnull_cnt, COUNT(DISTINCT t.cust_id) AS distinct_cnt, COUNT(h.cust_id) AS matched_cnt, CASE WHEN COUNT(t.cust_id) = 0 THEN 1 ELSE ROUND(COUNT(h.cust_id) * 1.0 / COUNT(t.cust_id), 4) END AS match_rate
FROM (SELECT cust_id FROM dws.dwb_opp_info_d WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_info_d)) t
LEFT JOIN (SELECT DISTINCT cust_id FROM dws.dim_customer) h
  ON t.cust_id = h.cust_id
UNION ALL
SELECT 'DWB_OPP_PLAN_D' AS src, 'cust_id' AS col, 'cust_id' AS to_col, COUNT(*) AS row_cnt, COUNT(t.cust_id) AS notnull_cnt, COUNT(DISTINCT t.cust_id) AS distinct_cnt, COUNT(h.cust_id) AS matched_cnt, CASE WHEN COUNT(t.cust_id) = 0 THEN 1 ELSE ROUND(COUNT(h.cust_id) * 1.0 / COUNT(t.cust_id), 4) END AS match_rate
FROM (SELECT cust_id FROM dws.dwb_opp_plan_d WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_plan_d)) t
LEFT JOIN (SELECT DISTINCT cust_id FROM dws.dim_customer) h
  ON t.cust_id = h.cust_id
UNION ALL
SELECT 'DWB_OPP_APPROVAL_D' AS src, 'cust_id' AS col, 'cust_id' AS to_col, COUNT(*) AS row_cnt, COUNT(t.cust_id) AS notnull_cnt, COUNT(DISTINCT t.cust_id) AS distinct_cnt, COUNT(h.cust_id) AS matched_cnt, CASE WHEN COUNT(t.cust_id) = 0 THEN 1 ELSE ROUND(COUNT(h.cust_id) * 1.0 / COUNT(t.cust_id), 4) END AS match_rate
FROM (SELECT cust_id FROM dws.dwb_opp_approval_d WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_approval_d)) t
LEFT JOIN (SELECT DISTINCT cust_id FROM dws.dim_customer) h
  ON t.cust_id = h.cust_id;

-- [S003] 指向「审批单」的列都能在主表 DWB_OPP_APPROVAL_D 里找到吗（每组指向一行；按 列 = 主表的 to 列 关联）  默认主张：all(matched_cnt = notnull_cnt)
--   DWB_OPP_APPROVAL_D 的必带条件：WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_approval_d)
--   DWB_OPP_INFO_D 的必带条件：WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_info_d)
SELECT 'DWB_OPP_INFO_D' AS src, 'apply_no' AS col, 'apply_no' AS to_col, COUNT(*) AS row_cnt, COUNT(t.apply_no) AS notnull_cnt, COUNT(DISTINCT t.apply_no) AS distinct_cnt, COUNT(h.apply_no) AS matched_cnt, CASE WHEN COUNT(t.apply_no) = 0 THEN 1 ELSE ROUND(COUNT(h.apply_no) * 1.0 / COUNT(t.apply_no), 4) END AS match_rate
FROM (SELECT apply_no, data_date FROM dws.dwb_opp_info_d WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_info_d)) t
LEFT JOIN (SELECT DISTINCT apply_no, data_date FROM dws.dwb_opp_approval_d WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_approval_d)) h
  ON t.apply_no = h.apply_no AND t.data_date = h.data_date;

-- [S004] 指向「产品」的列两两对照：装的是同一批标识吗（每对一行）——没有主表，只能这样弱验证  默认主张：all(both_cnt > 0)
--   DWB_OPP_APPROVAL_D 的必带条件：WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_approval_d)
--   DWB_OPP_INFO_D 的必带条件：WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_info_d)
SELECT 'DWB_OPP_INFO_D' AS src_a, 'prod_code' AS col_a, 'DWB_OPP_APPROVAL_D' AS src_b, 'prod_code' AS col_b, (SELECT COUNT(*) FROM (SELECT DISTINCT prod_code AS v FROM dws.dwb_opp_info_d WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_info_d) AND prod_code IS NOT NULL)) AS distinct_a, (SELECT COUNT(*) FROM (SELECT DISTINCT prod_code AS v FROM dws.dwb_opp_approval_d WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_approval_d) AND prod_code IS NOT NULL)) AS distinct_b, (SELECT COUNT(*) FROM (SELECT DISTINCT prod_code AS v FROM dws.dwb_opp_info_d WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_info_d) AND prod_code IS NOT NULL) WHERE v IN (SELECT v FROM (SELECT DISTINCT prod_code AS v FROM dws.dwb_opp_approval_d WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_approval_d) AND prod_code IS NOT NULL))) AS both_cnt;

-- [S005] 指向「客户经理」的列两两对照：装的是同一批标识吗（每对一行）——没有主表，只能这样弱验证  默认主张：all(both_cnt > 0)
--   DWB_OPP_INFO_D 的必带条件：WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_info_d)
SELECT 'DWB_OPP_INFO_D' AS src_a, 'manager_id' AS col_a, 'DIM_CUSTOMER' AS src_b, 'manager_id' AS col_b, (SELECT COUNT(*) FROM (SELECT DISTINCT manager_id AS v FROM dws.dwb_opp_info_d WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_info_d) AND manager_id IS NOT NULL)) AS distinct_a, (SELECT COUNT(*) FROM (SELECT DISTINCT manager_id AS v FROM dws.dim_customer WHERE manager_id IS NOT NULL)) AS distinct_b, (SELECT COUNT(*) FROM (SELECT DISTINCT manager_id AS v FROM dws.dwb_opp_info_d WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_info_d) AND manager_id IS NOT NULL) WHERE v IN (SELECT v FROM (SELECT DISTINCT manager_id AS v FROM dws.dim_customer WHERE manager_id IS NOT NULL))) AS both_cnt;

-- 没法检查的对象：区域（没有主表，只有一组指向：指向检查、弱验证都做不了）
