-- profile 脚本：dws.dwb_cust_asset_d
-- 方言：dws｜范围：全表｜生成时间：2026-12-18 18:03:20
-- 逐条执行（每条都是单条 SELECT，只读聚合）；结果按语句编号转录到结果文件
-- 转录要求：columns 填结果列名，rows 填原始行（每行一个列表），不要加工、不要推算

-- [S001] 范围内的总行数
SELECT COUNT(*) AS row_cnt
FROM dws.dwb_cust_asset_d;

-- [S002] 列画像：cust_id … dep_txn_m1
SELECT
  COUNT(cust_id) AS F001_notnull,
  COUNT(DISTINCT cust_id) AS F001_distinct,
  MIN(cust_id) AS F001_min,
  MAX(cust_id) AS F001_max,
  COUNT(region_id) AS F002_notnull,
  COUNT(DISTINCT region_id) AS F002_distinct,
  MIN(region_id) AS F002_min,
  MAX(region_id) AS F002_max,
  COUNT(cust_name) AS F003_notnull,
  COUNT(DISTINCT cust_name) AS F003_distinct,
  MIN(cust_name) AS F003_min,
  MAX(cust_name) AS F003_max,
  COUNT(cust_type) AS F004_notnull,
  COUNT(DISTINCT cust_type) AS F004_distinct,
  MIN(cust_type) AS F004_min,
  MAX(cust_type) AS F004_max,
  COUNT(cust_type_name) AS F005_notnull,
  COUNT(DISTINCT cust_type_name) AS F005_distinct,
  MIN(cust_type_name) AS F005_min,
  MAX(cust_type_name) AS F005_max,
  COUNT(cert_no) AS F006_notnull,
  COUNT(DISTINCT cert_no) AS F006_distinct,
  MIN(cert_no) AS F006_min,
  MAX(cert_no) AS F006_max,
  COUNT(region_name) AS F007_notnull,
  COUNT(DISTINCT region_name) AS F007_distinct,
  MIN(region_name) AS F007_min,
  MAX(region_name) AS F007_max,
  COUNT(region_lvl) AS F008_notnull,
  COUNT(DISTINCT region_lvl) AS F008_distinct,
  MIN(region_lvl) AS F008_min,
  MAX(region_lvl) AS F008_max,
  COUNT(branch_id) AS F009_notnull,
  COUNT(DISTINCT branch_id) AS F009_distinct,
  MIN(branch_id) AS F009_min,
  MAX(branch_id) AS F009_max,
  COUNT(join_date) AS F010_notnull,
  COUNT(DISTINCT join_date) AS F010_distinct,
  MIN(join_date) AS F010_min,
  MAX(join_date) AS F010_max,
  COUNT(dep_bal_cur) AS F011_notnull,
  COUNT(DISTINCT dep_bal_cur) AS F011_distinct,
  MIN(dep_bal_cur) AS F011_min,
  MAX(dep_bal_cur) AS F011_max,
  COUNT(dep_bal_m1) AS F012_notnull,
  COUNT(DISTINCT dep_bal_m1) AS F012_distinct,
  MIN(dep_bal_m1) AS F012_min,
  MAX(dep_bal_m1) AS F012_max,
  COUNT(dep_bal_m3) AS F013_notnull,
  COUNT(DISTINCT dep_bal_m3) AS F013_distinct,
  MIN(dep_bal_m3) AS F013_min,
  MAX(dep_bal_m3) AS F013_max,
  COUNT(dep_bal_m12) AS F014_notnull,
  COUNT(DISTINCT dep_bal_m12) AS F014_distinct,
  MIN(dep_bal_m12) AS F014_min,
  MAX(dep_bal_m12) AS F014_max,
  COUNT(dep_cnt_cur) AS F015_notnull,
  COUNT(DISTINCT dep_cnt_cur) AS F015_distinct,
  MIN(dep_cnt_cur) AS F015_min,
  MAX(dep_cnt_cur) AS F015_max,
  COUNT(dep_cnt_m1) AS F016_notnull,
  COUNT(DISTINCT dep_cnt_m1) AS F016_distinct,
  MIN(dep_cnt_m1) AS F016_min,
  MAX(dep_cnt_m1) AS F016_max,
  COUNT(dep_cnt_m3) AS F017_notnull,
  COUNT(DISTINCT dep_cnt_m3) AS F017_distinct,
  MIN(dep_cnt_m3) AS F017_min,
  MAX(dep_cnt_m3) AS F017_max,
  COUNT(dep_cnt_m12) AS F018_notnull,
  COUNT(DISTINCT dep_cnt_m12) AS F018_distinct,
  MIN(dep_cnt_m12) AS F018_min,
  MAX(dep_cnt_m12) AS F018_max,
  COUNT(dep_txn_cur) AS F019_notnull,
  COUNT(DISTINCT dep_txn_cur) AS F019_distinct,
  MIN(dep_txn_cur) AS F019_min,
  MAX(dep_txn_cur) AS F019_max,
  COUNT(dep_txn_m1) AS F020_notnull,
  COUNT(DISTINCT dep_txn_m1) AS F020_distinct,
  MIN(dep_txn_m1) AS F020_min,
  MAX(dep_txn_m1) AS F020_max
FROM dws.dwb_cust_asset_d;

-- [S003] 列画像：dep_txn_m3 … wea_avg_m1
SELECT
  COUNT(dep_txn_m3) AS F021_notnull,
  COUNT(DISTINCT dep_txn_m3) AS F021_distinct,
  MIN(dep_txn_m3) AS F021_min,
  MAX(dep_txn_m3) AS F021_max,
  COUNT(dep_txn_m12) AS F022_notnull,
  COUNT(DISTINCT dep_txn_m12) AS F022_distinct,
  MIN(dep_txn_m12) AS F022_min,
  MAX(dep_txn_m12) AS F022_max,
  COUNT(dep_avg_cur) AS F023_notnull,
  COUNT(DISTINCT dep_avg_cur) AS F023_distinct,
  MIN(dep_avg_cur) AS F023_min,
  MAX(dep_avg_cur) AS F023_max,
  COUNT(dep_avg_m1) AS F024_notnull,
  COUNT(DISTINCT dep_avg_m1) AS F024_distinct,
  MIN(dep_avg_m1) AS F024_min,
  MAX(dep_avg_m1) AS F024_max,
  COUNT(dep_avg_m3) AS F025_notnull,
  COUNT(DISTINCT dep_avg_m3) AS F025_distinct,
  MIN(dep_avg_m3) AS F025_min,
  MAX(dep_avg_m3) AS F025_max,
  COUNT(dep_avg_m12) AS F026_notnull,
  COUNT(DISTINCT dep_avg_m12) AS F026_distinct,
  MIN(dep_avg_m12) AS F026_min,
  MAX(dep_avg_m12) AS F026_max,
  COUNT(wea_bal_cur) AS F027_notnull,
  COUNT(DISTINCT wea_bal_cur) AS F027_distinct,
  MIN(wea_bal_cur) AS F027_min,
  MAX(wea_bal_cur) AS F027_max,
  COUNT(wea_bal_m1) AS F028_notnull,
  COUNT(DISTINCT wea_bal_m1) AS F028_distinct,
  MIN(wea_bal_m1) AS F028_min,
  MAX(wea_bal_m1) AS F028_max,
  COUNT(wea_bal_m3) AS F029_notnull,
  COUNT(DISTINCT wea_bal_m3) AS F029_distinct,
  MIN(wea_bal_m3) AS F029_min,
  MAX(wea_bal_m3) AS F029_max,
  COUNT(wea_bal_m12) AS F030_notnull,
  COUNT(DISTINCT wea_bal_m12) AS F030_distinct,
  MIN(wea_bal_m12) AS F030_min,
  MAX(wea_bal_m12) AS F030_max,
  COUNT(wea_cnt_cur) AS F031_notnull,
  COUNT(DISTINCT wea_cnt_cur) AS F031_distinct,
  MIN(wea_cnt_cur) AS F031_min,
  MAX(wea_cnt_cur) AS F031_max,
  COUNT(wea_cnt_m1) AS F032_notnull,
  COUNT(DISTINCT wea_cnt_m1) AS F032_distinct,
  MIN(wea_cnt_m1) AS F032_min,
  MAX(wea_cnt_m1) AS F032_max,
  COUNT(wea_cnt_m3) AS F033_notnull,
  COUNT(DISTINCT wea_cnt_m3) AS F033_distinct,
  MIN(wea_cnt_m3) AS F033_min,
  MAX(wea_cnt_m3) AS F033_max,
  COUNT(wea_cnt_m12) AS F034_notnull,
  COUNT(DISTINCT wea_cnt_m12) AS F034_distinct,
  MIN(wea_cnt_m12) AS F034_min,
  MAX(wea_cnt_m12) AS F034_max,
  COUNT(wea_txn_cur) AS F035_notnull,
  COUNT(DISTINCT wea_txn_cur) AS F035_distinct,
  MIN(wea_txn_cur) AS F035_min,
  MAX(wea_txn_cur) AS F035_max,
  COUNT(wea_txn_m1) AS F036_notnull,
  COUNT(DISTINCT wea_txn_m1) AS F036_distinct,
  MIN(wea_txn_m1) AS F036_min,
  MAX(wea_txn_m1) AS F036_max,
  COUNT(wea_txn_m3) AS F037_notnull,
  COUNT(DISTINCT wea_txn_m3) AS F037_distinct,
  MIN(wea_txn_m3) AS F037_min,
  MAX(wea_txn_m3) AS F037_max,
  COUNT(wea_txn_m12) AS F038_notnull,
  COUNT(DISTINCT wea_txn_m12) AS F038_distinct,
  MIN(wea_txn_m12) AS F038_min,
  MAX(wea_txn_m12) AS F038_max,
  COUNT(wea_avg_cur) AS F039_notnull,
  COUNT(DISTINCT wea_avg_cur) AS F039_distinct,
  MIN(wea_avg_cur) AS F039_min,
  MAX(wea_avg_cur) AS F039_max,
  COUNT(wea_avg_m1) AS F040_notnull,
  COUNT(DISTINCT wea_avg_m1) AS F040_distinct,
  MIN(wea_avg_m1) AS F040_min,
  MAX(wea_avg_m1) AS F040_max
FROM dws.dwb_cust_asset_d;

-- [S004] 列画像：wea_avg_m3 … loa_bal_m1
SELECT
  COUNT(wea_avg_m3) AS F041_notnull,
  COUNT(DISTINCT wea_avg_m3) AS F041_distinct,
  MIN(wea_avg_m3) AS F041_min,
  MAX(wea_avg_m3) AS F041_max,
  COUNT(wea_avg_m12) AS F042_notnull,
  COUNT(DISTINCT wea_avg_m12) AS F042_distinct,
  MIN(wea_avg_m12) AS F042_min,
  MAX(wea_avg_m12) AS F042_max,
  COUNT(fnd_bal_cur) AS F043_notnull,
  COUNT(DISTINCT fnd_bal_cur) AS F043_distinct,
  MIN(fnd_bal_cur) AS F043_min,
  MAX(fnd_bal_cur) AS F043_max,
  COUNT(fnd_bal_m1) AS F044_notnull,
  COUNT(DISTINCT fnd_bal_m1) AS F044_distinct,
  MIN(fnd_bal_m1) AS F044_min,
  MAX(fnd_bal_m1) AS F044_max,
  COUNT(fnd_bal_m3) AS F045_notnull,
  COUNT(DISTINCT fnd_bal_m3) AS F045_distinct,
  MIN(fnd_bal_m3) AS F045_min,
  MAX(fnd_bal_m3) AS F045_max,
  COUNT(fnd_bal_m12) AS F046_notnull,
  COUNT(DISTINCT fnd_bal_m12) AS F046_distinct,
  MIN(fnd_bal_m12) AS F046_min,
  MAX(fnd_bal_m12) AS F046_max,
  COUNT(fnd_cnt_cur) AS F047_notnull,
  COUNT(DISTINCT fnd_cnt_cur) AS F047_distinct,
  MIN(fnd_cnt_cur) AS F047_min,
  MAX(fnd_cnt_cur) AS F047_max,
  COUNT(fnd_cnt_m1) AS F048_notnull,
  COUNT(DISTINCT fnd_cnt_m1) AS F048_distinct,
  MIN(fnd_cnt_m1) AS F048_min,
  MAX(fnd_cnt_m1) AS F048_max,
  COUNT(fnd_cnt_m3) AS F049_notnull,
  COUNT(DISTINCT fnd_cnt_m3) AS F049_distinct,
  MIN(fnd_cnt_m3) AS F049_min,
  MAX(fnd_cnt_m3) AS F049_max,
  COUNT(fnd_cnt_m12) AS F050_notnull,
  COUNT(DISTINCT fnd_cnt_m12) AS F050_distinct,
  MIN(fnd_cnt_m12) AS F050_min,
  MAX(fnd_cnt_m12) AS F050_max,
  COUNT(fnd_txn_cur) AS F051_notnull,
  COUNT(DISTINCT fnd_txn_cur) AS F051_distinct,
  MIN(fnd_txn_cur) AS F051_min,
  MAX(fnd_txn_cur) AS F051_max,
  COUNT(fnd_txn_m1) AS F052_notnull,
  COUNT(DISTINCT fnd_txn_m1) AS F052_distinct,
  MIN(fnd_txn_m1) AS F052_min,
  MAX(fnd_txn_m1) AS F052_max,
  COUNT(fnd_txn_m3) AS F053_notnull,
  COUNT(DISTINCT fnd_txn_m3) AS F053_distinct,
  MIN(fnd_txn_m3) AS F053_min,
  MAX(fnd_txn_m3) AS F053_max,
  COUNT(fnd_txn_m12) AS F054_notnull,
  COUNT(DISTINCT fnd_txn_m12) AS F054_distinct,
  MIN(fnd_txn_m12) AS F054_min,
  MAX(fnd_txn_m12) AS F054_max,
  COUNT(fnd_avg_cur) AS F055_notnull,
  COUNT(DISTINCT fnd_avg_cur) AS F055_distinct,
  MIN(fnd_avg_cur) AS F055_min,
  MAX(fnd_avg_cur) AS F055_max,
  COUNT(fnd_avg_m1) AS F056_notnull,
  COUNT(DISTINCT fnd_avg_m1) AS F056_distinct,
  MIN(fnd_avg_m1) AS F056_min,
  MAX(fnd_avg_m1) AS F056_max,
  COUNT(fnd_avg_m3) AS F057_notnull,
  COUNT(DISTINCT fnd_avg_m3) AS F057_distinct,
  MIN(fnd_avg_m3) AS F057_min,
  MAX(fnd_avg_m3) AS F057_max,
  COUNT(fnd_avg_m12) AS F058_notnull,
  COUNT(DISTINCT fnd_avg_m12) AS F058_distinct,
  MIN(fnd_avg_m12) AS F058_min,
  MAX(fnd_avg_m12) AS F058_max,
  COUNT(loa_bal_cur) AS F059_notnull,
  COUNT(DISTINCT loa_bal_cur) AS F059_distinct,
  MIN(loa_bal_cur) AS F059_min,
  MAX(loa_bal_cur) AS F059_max,
  COUNT(loa_bal_m1) AS F060_notnull,
  COUNT(DISTINCT loa_bal_m1) AS F060_distinct,
  MIN(loa_bal_m1) AS F060_min,
  MAX(loa_bal_m1) AS F060_max
FROM dws.dwb_cust_asset_d;

-- [S005] 列画像：loa_bal_m3 … ins_cnt_m1
SELECT
  COUNT(loa_bal_m3) AS F061_notnull,
  COUNT(DISTINCT loa_bal_m3) AS F061_distinct,
  MIN(loa_bal_m3) AS F061_min,
  MAX(loa_bal_m3) AS F061_max,
  COUNT(loa_bal_m12) AS F062_notnull,
  COUNT(DISTINCT loa_bal_m12) AS F062_distinct,
  MIN(loa_bal_m12) AS F062_min,
  MAX(loa_bal_m12) AS F062_max,
  COUNT(loa_cnt_cur) AS F063_notnull,
  COUNT(DISTINCT loa_cnt_cur) AS F063_distinct,
  MIN(loa_cnt_cur) AS F063_min,
  MAX(loa_cnt_cur) AS F063_max,
  COUNT(loa_cnt_m1) AS F064_notnull,
  COUNT(DISTINCT loa_cnt_m1) AS F064_distinct,
  MIN(loa_cnt_m1) AS F064_min,
  MAX(loa_cnt_m1) AS F064_max,
  COUNT(loa_cnt_m3) AS F065_notnull,
  COUNT(DISTINCT loa_cnt_m3) AS F065_distinct,
  MIN(loa_cnt_m3) AS F065_min,
  MAX(loa_cnt_m3) AS F065_max,
  COUNT(loa_cnt_m12) AS F066_notnull,
  COUNT(DISTINCT loa_cnt_m12) AS F066_distinct,
  MIN(loa_cnt_m12) AS F066_min,
  MAX(loa_cnt_m12) AS F066_max,
  COUNT(loa_txn_cur) AS F067_notnull,
  COUNT(DISTINCT loa_txn_cur) AS F067_distinct,
  MIN(loa_txn_cur) AS F067_min,
  MAX(loa_txn_cur) AS F067_max,
  COUNT(loa_txn_m1) AS F068_notnull,
  COUNT(DISTINCT loa_txn_m1) AS F068_distinct,
  MIN(loa_txn_m1) AS F068_min,
  MAX(loa_txn_m1) AS F068_max,
  COUNT(loa_txn_m3) AS F069_notnull,
  COUNT(DISTINCT loa_txn_m3) AS F069_distinct,
  MIN(loa_txn_m3) AS F069_min,
  MAX(loa_txn_m3) AS F069_max,
  COUNT(loa_txn_m12) AS F070_notnull,
  COUNT(DISTINCT loa_txn_m12) AS F070_distinct,
  MIN(loa_txn_m12) AS F070_min,
  MAX(loa_txn_m12) AS F070_max,
  COUNT(loa_avg_cur) AS F071_notnull,
  COUNT(DISTINCT loa_avg_cur) AS F071_distinct,
  MIN(loa_avg_cur) AS F071_min,
  MAX(loa_avg_cur) AS F071_max,
  COUNT(loa_avg_m1) AS F072_notnull,
  COUNT(DISTINCT loa_avg_m1) AS F072_distinct,
  MIN(loa_avg_m1) AS F072_min,
  MAX(loa_avg_m1) AS F072_max,
  COUNT(loa_avg_m3) AS F073_notnull,
  COUNT(DISTINCT loa_avg_m3) AS F073_distinct,
  MIN(loa_avg_m3) AS F073_min,
  MAX(loa_avg_m3) AS F073_max,
  COUNT(loa_avg_m12) AS F074_notnull,
  COUNT(DISTINCT loa_avg_m12) AS F074_distinct,
  MIN(loa_avg_m12) AS F074_min,
  MAX(loa_avg_m12) AS F074_max,
  COUNT(ins_bal_cur) AS F075_notnull,
  COUNT(DISTINCT ins_bal_cur) AS F075_distinct,
  MIN(ins_bal_cur) AS F075_min,
  MAX(ins_bal_cur) AS F075_max,
  COUNT(ins_bal_m1) AS F076_notnull,
  COUNT(DISTINCT ins_bal_m1) AS F076_distinct,
  MIN(ins_bal_m1) AS F076_min,
  MAX(ins_bal_m1) AS F076_max,
  COUNT(ins_bal_m3) AS F077_notnull,
  COUNT(DISTINCT ins_bal_m3) AS F077_distinct,
  MIN(ins_bal_m3) AS F077_min,
  MAX(ins_bal_m3) AS F077_max,
  COUNT(ins_bal_m12) AS F078_notnull,
  COUNT(DISTINCT ins_bal_m12) AS F078_distinct,
  MIN(ins_bal_m12) AS F078_min,
  MAX(ins_bal_m12) AS F078_max,
  COUNT(ins_cnt_cur) AS F079_notnull,
  COUNT(DISTINCT ins_cnt_cur) AS F079_distinct,
  MIN(ins_cnt_cur) AS F079_min,
  MAX(ins_cnt_cur) AS F079_max,
  COUNT(ins_cnt_m1) AS F080_notnull,
  COUNT(DISTINCT ins_cnt_m1) AS F080_distinct,
  MIN(ins_cnt_m1) AS F080_min,
  MAX(ins_cnt_m1) AS F080_max
FROM dws.dwb_cust_asset_d;

-- [S006] 列画像：ins_cnt_m3 … bon_txn_m1
SELECT
  COUNT(ins_cnt_m3) AS F081_notnull,
  COUNT(DISTINCT ins_cnt_m3) AS F081_distinct,
  MIN(ins_cnt_m3) AS F081_min,
  MAX(ins_cnt_m3) AS F081_max,
  COUNT(ins_cnt_m12) AS F082_notnull,
  COUNT(DISTINCT ins_cnt_m12) AS F082_distinct,
  MIN(ins_cnt_m12) AS F082_min,
  MAX(ins_cnt_m12) AS F082_max,
  COUNT(ins_txn_cur) AS F083_notnull,
  COUNT(DISTINCT ins_txn_cur) AS F083_distinct,
  MIN(ins_txn_cur) AS F083_min,
  MAX(ins_txn_cur) AS F083_max,
  COUNT(ins_txn_m1) AS F084_notnull,
  COUNT(DISTINCT ins_txn_m1) AS F084_distinct,
  MIN(ins_txn_m1) AS F084_min,
  MAX(ins_txn_m1) AS F084_max,
  COUNT(ins_txn_m3) AS F085_notnull,
  COUNT(DISTINCT ins_txn_m3) AS F085_distinct,
  MIN(ins_txn_m3) AS F085_min,
  MAX(ins_txn_m3) AS F085_max,
  COUNT(ins_txn_m12) AS F086_notnull,
  COUNT(DISTINCT ins_txn_m12) AS F086_distinct,
  MIN(ins_txn_m12) AS F086_min,
  MAX(ins_txn_m12) AS F086_max,
  COUNT(ins_avg_cur) AS F087_notnull,
  COUNT(DISTINCT ins_avg_cur) AS F087_distinct,
  MIN(ins_avg_cur) AS F087_min,
  MAX(ins_avg_cur) AS F087_max,
  COUNT(ins_avg_m1) AS F088_notnull,
  COUNT(DISTINCT ins_avg_m1) AS F088_distinct,
  MIN(ins_avg_m1) AS F088_min,
  MAX(ins_avg_m1) AS F088_max,
  COUNT(ins_avg_m3) AS F089_notnull,
  COUNT(DISTINCT ins_avg_m3) AS F089_distinct,
  MIN(ins_avg_m3) AS F089_min,
  MAX(ins_avg_m3) AS F089_max,
  COUNT(ins_avg_m12) AS F090_notnull,
  COUNT(DISTINCT ins_avg_m12) AS F090_distinct,
  MIN(ins_avg_m12) AS F090_min,
  MAX(ins_avg_m12) AS F090_max,
  COUNT(bon_bal_cur) AS F091_notnull,
  COUNT(DISTINCT bon_bal_cur) AS F091_distinct,
  MIN(bon_bal_cur) AS F091_min,
  MAX(bon_bal_cur) AS F091_max,
  COUNT(bon_bal_m1) AS F092_notnull,
  COUNT(DISTINCT bon_bal_m1) AS F092_distinct,
  MIN(bon_bal_m1) AS F092_min,
  MAX(bon_bal_m1) AS F092_max,
  COUNT(bon_bal_m3) AS F093_notnull,
  COUNT(DISTINCT bon_bal_m3) AS F093_distinct,
  MIN(bon_bal_m3) AS F093_min,
  MAX(bon_bal_m3) AS F093_max,
  COUNT(bon_bal_m12) AS F094_notnull,
  COUNT(DISTINCT bon_bal_m12) AS F094_distinct,
  MIN(bon_bal_m12) AS F094_min,
  MAX(bon_bal_m12) AS F094_max,
  COUNT(bon_cnt_cur) AS F095_notnull,
  COUNT(DISTINCT bon_cnt_cur) AS F095_distinct,
  MIN(bon_cnt_cur) AS F095_min,
  MAX(bon_cnt_cur) AS F095_max,
  COUNT(bon_cnt_m1) AS F096_notnull,
  COUNT(DISTINCT bon_cnt_m1) AS F096_distinct,
  MIN(bon_cnt_m1) AS F096_min,
  MAX(bon_cnt_m1) AS F096_max,
  COUNT(bon_cnt_m3) AS F097_notnull,
  COUNT(DISTINCT bon_cnt_m3) AS F097_distinct,
  MIN(bon_cnt_m3) AS F097_min,
  MAX(bon_cnt_m3) AS F097_max,
  COUNT(bon_cnt_m12) AS F098_notnull,
  COUNT(DISTINCT bon_cnt_m12) AS F098_distinct,
  MIN(bon_cnt_m12) AS F098_min,
  MAX(bon_cnt_m12) AS F098_max,
  COUNT(bon_txn_cur) AS F099_notnull,
  COUNT(DISTINCT bon_txn_cur) AS F099_distinct,
  MIN(bon_txn_cur) AS F099_min,
  MAX(bon_txn_cur) AS F099_max,
  COUNT(bon_txn_m1) AS F100_notnull,
  COUNT(DISTINCT bon_txn_m1) AS F100_distinct,
  MIN(bon_txn_m1) AS F100_min,
  MAX(bon_txn_m1) AS F100_max
FROM dws.dwb_cust_asset_d;

-- [S007] 列画像：bon_txn_m3 … is_risk_cust
SELECT
  COUNT(bon_txn_m3) AS F101_notnull,
  COUNT(DISTINCT bon_txn_m3) AS F101_distinct,
  MIN(bon_txn_m3) AS F101_min,
  MAX(bon_txn_m3) AS F101_max,
  COUNT(bon_txn_m12) AS F102_notnull,
  COUNT(DISTINCT bon_txn_m12) AS F102_distinct,
  MIN(bon_txn_m12) AS F102_min,
  MAX(bon_txn_m12) AS F102_max,
  COUNT(bon_avg_cur) AS F103_notnull,
  COUNT(DISTINCT bon_avg_cur) AS F103_distinct,
  MIN(bon_avg_cur) AS F103_min,
  MAX(bon_avg_cur) AS F103_max,
  COUNT(bon_avg_m1) AS F104_notnull,
  COUNT(DISTINCT bon_avg_m1) AS F104_distinct,
  MIN(bon_avg_m1) AS F104_min,
  MAX(bon_avg_m1) AS F104_max,
  COUNT(bon_avg_m3) AS F105_notnull,
  COUNT(DISTINCT bon_avg_m3) AS F105_distinct,
  MIN(bon_avg_m3) AS F105_min,
  MAX(bon_avg_m3) AS F105_max,
  COUNT(bon_avg_m12) AS F106_notnull,
  COUNT(DISTINCT bon_avg_m12) AS F106_distinct,
  MIN(bon_avg_m12) AS F106_min,
  MAX(bon_avg_m12) AS F106_max,
  COUNT(is_hold_dep) AS F107_notnull,
  COUNT(DISTINCT is_hold_dep) AS F107_distinct,
  MIN(is_hold_dep) AS F107_min,
  MAX(is_hold_dep) AS F107_max,
  COUNT(is_hold_wea) AS F108_notnull,
  COUNT(DISTINCT is_hold_wea) AS F108_distinct,
  MIN(is_hold_wea) AS F108_min,
  MAX(is_hold_wea) AS F108_max,
  COUNT(is_hold_fnd) AS F109_notnull,
  COUNT(DISTINCT is_hold_fnd) AS F109_distinct,
  MIN(is_hold_fnd) AS F109_min,
  MAX(is_hold_fnd) AS F109_max,
  COUNT(is_hold_loa) AS F110_notnull,
  COUNT(DISTINCT is_hold_loa) AS F110_distinct,
  MIN(is_hold_loa) AS F110_min,
  MAX(is_hold_loa) AS F110_max,
  COUNT(is_hold_ins) AS F111_notnull,
  COUNT(DISTINCT is_hold_ins) AS F111_distinct,
  MIN(is_hold_ins) AS F111_min,
  MAX(is_hold_ins) AS F111_max,
  COUNT(is_hold_bon) AS F112_notnull,
  COUNT(DISTINCT is_hold_bon) AS F112_distinct,
  MIN(is_hold_bon) AS F112_min,
  MAX(is_hold_bon) AS F112_max,
  COUNT(is_hold_dep_12m) AS F113_notnull,
  COUNT(DISTINCT is_hold_dep_12m) AS F113_distinct,
  MIN(is_hold_dep_12m) AS F113_min,
  MAX(is_hold_dep_12m) AS F113_max,
  COUNT(is_hold_wea_12m) AS F114_notnull,
  COUNT(DISTINCT is_hold_wea_12m) AS F114_distinct,
  MIN(is_hold_wea_12m) AS F114_min,
  MAX(is_hold_wea_12m) AS F114_max,
  COUNT(is_hold_fnd_12m) AS F115_notnull,
  COUNT(DISTINCT is_hold_fnd_12m) AS F115_distinct,
  MIN(is_hold_fnd_12m) AS F115_min,
  MAX(is_hold_fnd_12m) AS F115_max,
  COUNT(is_hold_loa_12m) AS F116_notnull,
  COUNT(DISTINCT is_hold_loa_12m) AS F116_distinct,
  MIN(is_hold_loa_12m) AS F116_min,
  MAX(is_hold_loa_12m) AS F116_max,
  COUNT(is_hold_ins_12m) AS F117_notnull,
  COUNT(DISTINCT is_hold_ins_12m) AS F117_distinct,
  MIN(is_hold_ins_12m) AS F117_min,
  MAX(is_hold_ins_12m) AS F117_max,
  COUNT(is_hold_bon_12m) AS F118_notnull,
  COUNT(DISTINCT is_hold_bon_12m) AS F118_distinct,
  MIN(is_hold_bon_12m) AS F118_min,
  MAX(is_hold_bon_12m) AS F118_max,
  COUNT(cust_lvl) AS F119_notnull,
  COUNT(DISTINCT cust_lvl) AS F119_distinct,
  MIN(cust_lvl) AS F119_min,
  MAX(cust_lvl) AS F119_max,
  COUNT(is_risk_cust) AS F120_notnull,
  COUNT(DISTINCT is_risk_cust) AS F120_distinct,
  MIN(is_risk_cust) AS F120_min,
  MAX(is_risk_cust) AS F120_max
FROM dws.dwb_cust_asset_d;

-- [S008] 列画像：first_txn_date … del_flag
SELECT
  COUNT(first_txn_date) AS F121_notnull,
  COUNT(DISTINCT first_txn_date) AS F121_distinct,
  MIN(first_txn_date) AS F121_min,
  MAX(first_txn_date) AS F121_max,
  COUNT(last_txn_date) AS F122_notnull,
  COUNT(DISTINCT last_txn_date) AS F122_distinct,
  MIN(last_txn_date) AS F122_min,
  MAX(last_txn_date) AS F122_max,
  COUNT(bal_rank_in_region) AS F123_notnull,
  COUNT(DISTINCT bal_rank_in_region) AS F123_distinct,
  MIN(bal_rank_in_region) AS F123_min,
  MAX(bal_rank_in_region) AS F123_max,
  COUNT(contact_phone) AS F124_notnull,
  COUNT(DISTINCT contact_phone) AS F124_distinct,
  MIN(contact_phone) AS F124_min,
  MAX(contact_phone) AS F124_max,
  COUNT(acct_cnt) AS F125_notnull,
  COUNT(DISTINCT acct_cnt) AS F125_distinct,
  MIN(acct_cnt) AS F125_min,
  MAX(acct_cnt) AS F125_max,
  COUNT(tot_bal) AS F126_notnull,
  COUNT(DISTINCT tot_bal) AS F126_distinct,
  MIN(tot_bal) AS F126_min,
  MAX(tot_bal) AS F126_max,
  COUNT(overdue_loa_bal) AS F127_notnull,
  COUNT(DISTINCT overdue_loa_bal) AS F127_distinct,
  MIN(overdue_loa_bal) AS F127_min,
  MAX(overdue_loa_bal) AS F127_max,
  COUNT(data_date) AS F128_notnull,
  COUNT(DISTINCT data_date) AS F128_distinct,
  MIN(data_date) AS F128_min,
  MAX(data_date) AS F128_max,
  COUNT(etl_cycle) AS F129_notnull,
  COUNT(DISTINCT etl_cycle) AS F129_distinct,
  MIN(etl_cycle) AS F129_min,
  MAX(etl_cycle) AS F129_max,
  COUNT(etl_time) AS F130_notnull,
  COUNT(DISTINCT etl_time) AS F130_distinct,
  MIN(etl_time) AS F130_min,
  MAX(etl_time) AS F130_max,
  COUNT(data_src) AS F131_notnull,
  COUNT(DISTINCT data_src) AS F131_distinct,
  MIN(data_src) AS F131_min,
  MAX(data_src) AS F131_max,
  COUNT(del_flag) AS F132_notnull,
  COUNT(DISTINCT del_flag) AS F132_distinct,
  MIN(del_flag) AS F132_min,
  MAX(del_flag) AS F132_max
FROM dws.dwb_cust_asset_d;

-- [K001] 粒度检查：(cust_id, data_date) 是否唯一（key_cnt 应等于 row_cnt）
SELECT COUNT(*) AS key_cnt
FROM (SELECT DISTINCT cust_id, data_date
FROM dws.dwb_cust_asset_d) k;

-- [K002] 粒度检查：(cert_no, data_date) 是否唯一（key_cnt 应等于 row_cnt）
SELECT COUNT(*) AS key_cnt
FROM (SELECT DISTINCT cert_no, data_date
FROM dws.dwb_cust_asset_d) k;

-- [K003] 粒度检查：(region_id) 是否唯一（key_cnt 应等于 row_cnt）
SELECT COUNT(*) AS key_cnt
FROM (SELECT DISTINCT region_id
FROM dws.dwb_cust_asset_d) k;

-- [T001] 分类取值：cust_type（客户类型）出现最多的 10 个值
SELECT cust_type AS v, COUNT(*) AS n
FROM dws.dwb_cust_asset_d
GROUP BY cust_type
ORDER BY n DESC
LIMIT 10;

-- [T002] 分类取值：cust_type_name（客户类型名称）出现最多的 10 个值
SELECT cust_type_name AS v, COUNT(*) AS n
FROM dws.dwb_cust_asset_d
GROUP BY cust_type_name
ORDER BY n DESC
LIMIT 10;

-- [T003] 分类取值：region_lvl（区域层级）出现最多的 10 个值
SELECT region_lvl AS v, COUNT(*) AS n
FROM dws.dwb_cust_asset_d
GROUP BY region_lvl
ORDER BY n DESC
LIMIT 10;

-- [T004] 分类取值：is_hold_dep（是否持有存款）出现最多的 10 个值
SELECT is_hold_dep AS v, COUNT(*) AS n
FROM dws.dwb_cust_asset_d
GROUP BY is_hold_dep
ORDER BY n DESC
LIMIT 10;

-- [T005] 分类取值：is_hold_wea（是否持有理财）出现最多的 10 个值
SELECT is_hold_wea AS v, COUNT(*) AS n
FROM dws.dwb_cust_asset_d
GROUP BY is_hold_wea
ORDER BY n DESC
LIMIT 10;

-- [T006] 分类取值：is_hold_fnd（是否持有基金）出现最多的 10 个值
SELECT is_hold_fnd AS v, COUNT(*) AS n
FROM dws.dwb_cust_asset_d
GROUP BY is_hold_fnd
ORDER BY n DESC
LIMIT 10;

-- [T007] 分类取值：is_hold_loa（是否持有贷款）出现最多的 10 个值
SELECT is_hold_loa AS v, COUNT(*) AS n
FROM dws.dwb_cust_asset_d
GROUP BY is_hold_loa
ORDER BY n DESC
LIMIT 10;

-- [T008] 分类取值：is_hold_ins（是否持有保险）出现最多的 10 个值
SELECT is_hold_ins AS v, COUNT(*) AS n
FROM dws.dwb_cust_asset_d
GROUP BY is_hold_ins
ORDER BY n DESC
LIMIT 10;

-- [T009] 分类取值：is_hold_bon（是否持有债券）出现最多的 10 个值
SELECT is_hold_bon AS v, COUNT(*) AS n
FROM dws.dwb_cust_asset_d
GROUP BY is_hold_bon
ORDER BY n DESC
LIMIT 10;

-- [T010] 分类取值：is_hold_dep_12m（近12月是否持有存款）出现最多的 10 个值
SELECT is_hold_dep_12m AS v, COUNT(*) AS n
FROM dws.dwb_cust_asset_d
GROUP BY is_hold_dep_12m
ORDER BY n DESC
LIMIT 10;

-- [T011] 分类取值：is_hold_wea_12m（近12月是否持有理财）出现最多的 10 个值
SELECT is_hold_wea_12m AS v, COUNT(*) AS n
FROM dws.dwb_cust_asset_d
GROUP BY is_hold_wea_12m
ORDER BY n DESC
LIMIT 10;

-- [T012] 分类取值：is_hold_fnd_12m（近12月是否持有基金）出现最多的 10 个值
SELECT is_hold_fnd_12m AS v, COUNT(*) AS n
FROM dws.dwb_cust_asset_d
GROUP BY is_hold_fnd_12m
ORDER BY n DESC
LIMIT 10;

-- [T013] 分类取值：is_hold_loa_12m（近12月是否持有贷款）出现最多的 10 个值
SELECT is_hold_loa_12m AS v, COUNT(*) AS n
FROM dws.dwb_cust_asset_d
GROUP BY is_hold_loa_12m
ORDER BY n DESC
LIMIT 10;

-- [T014] 分类取值：is_hold_ins_12m（近12月是否持有保险）出现最多的 10 个值
SELECT is_hold_ins_12m AS v, COUNT(*) AS n
FROM dws.dwb_cust_asset_d
GROUP BY is_hold_ins_12m
ORDER BY n DESC
LIMIT 10;

-- [T015] 分类取值：is_hold_bon_12m（近12月是否持有债券）出现最多的 10 个值
SELECT is_hold_bon_12m AS v, COUNT(*) AS n
FROM dws.dwb_cust_asset_d
GROUP BY is_hold_bon_12m
ORDER BY n DESC
LIMIT 10;

-- [T016] 分类取值：cust_lvl（客户等级）出现最多的 10 个值
SELECT cust_lvl AS v, COUNT(*) AS n
FROM dws.dwb_cust_asset_d
GROUP BY cust_lvl
ORDER BY n DESC
LIMIT 10;

-- [T017] 分类取值：is_risk_cust（是否风险客户）出现最多的 10 个值
SELECT is_risk_cust AS v, COUNT(*) AS n
FROM dws.dwb_cust_asset_d
GROUP BY is_risk_cust
ORDER BY n DESC
LIMIT 10;

-- [T018] 分类取值：del_flag（删除标志）出现最多的 10 个值
SELECT del_flag AS v, COUNT(*) AS n
FROM dws.dwb_cust_asset_d
GROUP BY del_flag
ORDER BY n DESC
LIMIT 10;
