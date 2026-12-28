-- 关联列画像脚本：对象级数据验证的第一步
-- 生成时间：<T>
-- 只有每张表每个关联列的行数、去重数、空值数，不含任何判断；每条语句带上该表的必带条件
-- 条件里的占位符（如 <数据日期>）换成实际值再执行；用 dbkit 逐条执行，
-- 把全部结果存进一个文件（每条语句一张表，表与表之间空一行），再 --stage log-profile --result-file 记下

-- [S001] DIM_CUSTOMER.cust_id：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT cust_id) AS distinct_cnt, SUM(CASE WHEN cust_id IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dim_customer;

-- [S002] DIM_CUSTOMER.cust_name：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT cust_name) AS distinct_cnt, SUM(CASE WHEN cust_name IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dim_customer;

-- [S003] DIM_CUSTOMER.manager_id：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT manager_id) AS distinct_cnt, SUM(CASE WHEN manager_id IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dim_customer;

-- [S004] DWB_OPP_INFO_D.opp_id：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT opp_id) AS distinct_cnt, SUM(CASE WHEN opp_id IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_info_d
WHERE data_date = '<数据日期>';

-- [S005] DWB_OPP_INFO_D.opp_name：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT opp_name) AS distinct_cnt, SUM(CASE WHEN opp_name IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_info_d
WHERE data_date = '<数据日期>';

-- [S006] DWB_OPP_INFO_D.cust_id：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT cust_id) AS distinct_cnt, SUM(CASE WHEN cust_id IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_info_d
WHERE data_date = '<数据日期>';

-- [S007] DWB_OPP_INFO_D.cust_name：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT cust_name) AS distinct_cnt, SUM(CASE WHEN cust_name IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_info_d
WHERE data_date = '<数据日期>';

-- [S008] DWB_OPP_INFO_D.prod_code：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT prod_code) AS distinct_cnt, SUM(CASE WHEN prod_code IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_info_d
WHERE data_date = '<数据日期>';

-- [S009] DWB_OPP_INFO_D.manager_id：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT manager_id) AS distinct_cnt, SUM(CASE WHEN manager_id IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_info_d
WHERE data_date = '<数据日期>';

-- [S010] DWB_OPP_INFO_D.apply_no：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT apply_no) AS distinct_cnt, SUM(CASE WHEN apply_no IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_info_d
WHERE data_date = '<数据日期>';

-- [S011] DWB_OPP_INFO_D.data_date：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT data_date) AS distinct_cnt, SUM(CASE WHEN data_date IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_info_d
WHERE data_date = '<数据日期>';

-- [S012] DWB_OPP_PLAN_D.plan_id：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT plan_id) AS distinct_cnt, SUM(CASE WHEN plan_id IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_plan_d
WHERE data_date = '<数据日期>';

-- [S013] DWB_OPP_PLAN_D.opp_id：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT opp_id) AS distinct_cnt, SUM(CASE WHEN opp_id IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_plan_d
WHERE data_date = '<数据日期>';

-- [S014] DWB_OPP_PLAN_D.opp_name：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT opp_name) AS distinct_cnt, SUM(CASE WHEN opp_name IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_plan_d
WHERE data_date = '<数据日期>';

-- [S015] DWB_OPP_PLAN_D.cust_id：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT cust_id) AS distinct_cnt, SUM(CASE WHEN cust_id IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_plan_d
WHERE data_date = '<数据日期>';

-- [S016] DWB_OPP_PLAN_D.data_date：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT data_date) AS distinct_cnt, SUM(CASE WHEN data_date IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_plan_d
WHERE data_date = '<数据日期>';

-- [S017] DWB_OPP_FCST_M.opp_id：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT opp_id) AS distinct_cnt, SUM(CASE WHEN opp_id IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_fcst_m
WHERE data_date = '<数据日期>';

-- [S018] DWB_OPP_FCST_M.fcst_month：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT fcst_month) AS distinct_cnt, SUM(CASE WHEN fcst_month IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_fcst_m
WHERE data_date = '<数据日期>';

-- [S019] DWB_OPP_FCST_M.data_date：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT data_date) AS distinct_cnt, SUM(CASE WHEN data_date IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_fcst_m
WHERE data_date = '<数据日期>';

-- [S020] DWB_OPP_APPROVAL_D.apply_no：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT apply_no) AS distinct_cnt, SUM(CASE WHEN apply_no IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_approval_d
WHERE data_date = '<数据日期>';

-- [S021] DWB_OPP_APPROVAL_D.cust_id：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT cust_id) AS distinct_cnt, SUM(CASE WHEN cust_id IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_approval_d
WHERE data_date = '<数据日期>';

-- [S022] DWB_OPP_APPROVAL_D.prod_code：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT prod_code) AS distinct_cnt, SUM(CASE WHEN prod_code IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_approval_d
WHERE data_date = '<数据日期>';

-- [S023] DWB_OPP_APPROVAL_D.opp_id：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT opp_id) AS distinct_cnt, SUM(CASE WHEN opp_id IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_approval_d
WHERE data_date = '<数据日期>';

-- [S024] DWB_OPP_APPROVAL_D.data_date：行数、去重数、空值数
SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT data_date) AS distinct_cnt, SUM(CASE WHEN data_date IS NULL THEN 1 ELSE 0 END) AS null_cnt
FROM dws.dwb_opp_approval_d
WHERE data_date = '<数据日期>';
