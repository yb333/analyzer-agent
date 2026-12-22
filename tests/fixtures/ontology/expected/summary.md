# 语义证据概要：DWB_CUST_ASSET_D

## 资产（事实）
- 目标表：`dws.dwb_cust_asset_d`（客户资产日表）
- 归属：项目 P_CUST_ASSET / 业务责任人 li_si / 分层 DWB / 数据源 DWS_EDW
- 写入形态：分区全量（分区级覆写（TRUNCATE PARTITION），分区条件：P_CUR）
- 调度：daily（cron `0 30 2 * * ?`，任务 TASK_DWB_CUST_ASSET_D_F）
- 分区：RANGE data_date｜分布键：cust_id
- 证据完备度：DDL 有 / DQ 有 / 字段 132 列

## 列的构成（事实）
- 按转换类型：直取 4 · 聚合/透视 122 · 窗口 1 · 常量/变量 5
- 按来源表：ods.ods_acct_balance_di（117 列） · ods.ods_cust_info_di（7 列） · 常量/变量（5 列） · ods.dim_region（2 列） · ods.ods_acct_balance_di, ods.ods_cust_info_di（1 列）
- 按类型族：number 100 · char1 14 · string 13 · date 4 · datetime 1
- 出现在关联条件里的列：cust_id, region_id
- 分组键列：cust_id, region_id, region_lvl, region_name
- 常量/变量列：data_date=TO_DATE('${P_CYCLE_ID}', 'YYYYMMDD') · etl_cycle='${P_CYCLE_ID}' · etl_time=CURRENT_TIMESTAMP · data_src='DWS_EDW' · del_flag='0'

## 键与约束（事实）
- DDL 主键：cust_id, data_date｜唯一键：(cert_no, data_date)｜非空列：cust_id, data_date, region_id
- 质量规则 DQ_0001 客户资产主键唯一性检查［唯一性/高］（唯一检查列：cust_id, data_date）：`SELECT cust_id, data_date FROM dws.dwb_cust_asset_d GROUP BY cust_id, data_date HAVING COUNT(*) > 1`
- 质量规则 DQ_0002 证件号唯一性检查［唯一性/高］（唯一检查列：cert_no, data_date）：`SELECT cert_no, data_date FROM dws.dwb_cust_asset_d WHERE data_date = '20261218' GROUP BY cert_no, data_date HAVING COUNT(*) > 1`
- 质量规则 DQ_0003 客户名称非空检查［非空/中］：`SELECT cust_id, data_date FROM dws.dwb_cust_asset_d WHERE cust_name IS NULL`

## 关联与资格（事实）
- step_1 INNER JOIN：a.cust_id = c.cust_id（ods.ods_acct_balance_di ↔ ods.ods_cust_info_di；落到目标表的列：cust_id）
- step_2 INNER JOIN：t.region_id = r.region_id（dws.tmp_cust_asset_detail ↔ ods.dim_region；落到目标表的列：region_id）
- step_2 过滤条件：t.stat_cycle IN ('CUR', 'M1', 'M3', 'M12')
  - 条件原子：t.stat_cycle IN (CUR, M1, M3, M12)

## CASE 规则（事实）
- cust_type_name（F005）：WHEN t.cust_type（外包 MAX） = P → 个人；WHEN t.cust_type（外包 MAX） = C → 企业；否则 → 未知
- is_hold_dep（F107）：WHEN t.stat_cycle = CUR AND t.prod_code = DEP → 1；否则 → 0
- is_hold_wea（F108）：WHEN t.stat_cycle = CUR AND t.prod_code = WEA → 1；否则 → 0
- is_hold_fnd（F109）：WHEN t.stat_cycle = CUR AND t.prod_code = FND → 1；否则 → 0
- is_hold_loa（F110）：WHEN t.stat_cycle = CUR AND t.prod_code = LOA → 1；否则 → 0
- is_hold_ins（F111）：WHEN t.stat_cycle = CUR AND t.prod_code = INS → 1；否则 → 0
- is_hold_bon（F112）：WHEN t.stat_cycle = CUR AND t.prod_code = BON → 1；否则 → 0
- is_hold_dep_12m（F113）：WHEN t.prod_code = DEP → 1；否则 → 0
- is_hold_wea_12m（F114）：WHEN t.prod_code = WEA → 1；否则 → 0
- is_hold_fnd_12m（F115）：WHEN t.prod_code = FND → 1；否则 → 0
- is_hold_loa_12m（F116）：WHEN t.prod_code = LOA → 1；否则 → 0
- is_hold_ins_12m（F117）：WHEN t.prod_code = INS → 1；否则 → 0
- is_hold_bon_12m（F118）：WHEN t.prod_code = BON → 1；否则 → 0
- cust_lvl（F119）：WHEN SUM(CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END) >= 5000000 → A；WHEN SUM(CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END) >= 1000000 → B；WHEN SUM(CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END) > 0 → C；否则 → D；【规则不完整，以表达式原文为准】
- is_risk_cust（F120）：WHEN t.risk_flag = 1 → Y；否则 → N
- 另有 99 列是「条件取值」形态（THEN 是列或表达式，常见于行转列）：例 dep_bal_cur：WHEN t.stat_cycle = CUR AND t.prod_code = DEP 取 t.balance；否则 → 0

## 聚合口径（事实）
- 范围 `step_2`：步骤 2 主查询｜分组键：t.cust_id, t.region_id, r.region_name, r.region_lvl｜过滤：t.stat_cycle IN (CUR, M1, M3, M12)
- SUM：27 列（范围 `step_2`）——参数都是表达式，例 SUM(CASE WHEN t.stat_cycle = 'CUR' AND t.prod_code = 'DEP' THEN t.balance ELSE 0 END) → dep_bal_cur、SUM(CASE WHEN t.stat_cycle = 'M1' AND t.prod_code = 'DEP' THEN t.balance ELSE 0 END) → dep_bal_m1
- COUNT DISTINCT：25 列（范围 `step_2`）——参数是单列的 1 列：COUNT(DISTINCT t.acct_id) → acct_cnt；参数是表达式的 24 列，例 COUNT(DISTINCT CASE WHEN t.stat_cycle = 'CUR' AND t.prod_code = 'DEP' THEN t.acct_id END) → dep_cnt_cur、COUNT(DISTINCT CASE WHEN t.stat_cycle = 'M1' AND t.prod_code = 'DEP' THEN t.acct_id END) → dep_cnt_m1
- AVG：24 列（范围 `step_2`）——参数都是表达式，例 AVG(CASE WHEN t.stat_cycle = 'CUR' AND t.prod_code = 'DEP' THEN t.balance END) → dep_avg_cur、AVG(CASE WHEN t.stat_cycle = 'M1' AND t.prod_code = 'DEP' THEN t.balance END) → dep_avg_m1
- COUNT：24 列（范围 `step_2`）——参数都是表达式，例 COUNT(CASE WHEN t.stat_cycle = 'CUR' AND t.prod_code = 'DEP' THEN t.acct_id END) → dep_txn_cur、COUNT(CASE WHEN t.stat_cycle = 'M1' AND t.prod_code = 'DEP' THEN t.acct_id END) → dep_txn_m1
- MAX：21 列（范围 `step_2`）——参数是单列的 8 列：MAX(t.cust_name) → cust_name、MAX(t.cust_type) → cust_type、MAX(t.cust_type) → cust_type_name、MAX(t.cert_no) → cert_no、MAX(t.branch_id) → branch_id、MAX(t.last_txn_date) → last_txn_date、MAX(t.mobile) → contact_phone、MAX(t.home_phone) → contact_phone；参数是表达式的 13 列，例 MAX(CASE WHEN t.stat_cycle = 'CUR' AND t.prod_code = 'DEP' THEN '1' ELSE '0' END) → is_hold_dep、MAX(CASE WHEN t.stat_cycle = 'CUR' AND t.prod_code = 'WEA' THEN '1' ELSE '0' END) → is_hold_wea
- MIN：2 列（范围 `step_2`）——MIN(t.join_date) → join_date、MIN(t.first_txn_date) → first_txn_date
- 窗口聚合 SUM：1 列（范围 `step_2`）——参数都是表达式，例 SUM(CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END) OVER (…) → bal_rank_in_region

## 窗口函数（事实）
- bal_rank_in_region（F123）：rank OVER (PARTITION BY region_id)

## 工具线索（仅供参考，可能不准——怎么归族、每列是什么角色、一行是什么，由你判断）
- 行类型线索：observation（依据：粒度键含时间列；写入方式=全量/分区覆写（每个周期重写一份）；该时间列是表的分区列）
- 被键/分组/窗口点名的列 [cust_id, data_date]：质量规则唯一检查、DDL 主键（DDL 主键；质量规则 DQ_0001）
- 被键/分组/窗口点名的列 [cert_no, data_date]：质量规则唯一检查、DDL 唯一键（DDL 唯一键；质量规则 DQ_0002）
- 被键/分组/窗口点名的列 [region_id]：窗口函数分区列（窗口分区列（bal_rank_in_region））
- 列名形态线索：度量 99 · 标志 13 · 标识 4 · 时间 4 · 技术 4 · 描述 3 · 分类 3 · 无 2
- 族候选 8 个（同源 / 同形 / 同名形态至少两条成立的聚在一起）：
  - G01：24 列，同源+同形+同名形态，固定词 avg，变化轴 bon、dep、fnd、ins、loa、wea × 当期、近1月、近12月、近3月，例 dep_avg_cur
  - G02：24 列，同源+同形+同名形态，固定词 bal，变化轴 bon、dep、fnd、ins、loa、wea × 当期、近1月、近12月、近3月，例 dep_bal_cur
  - G03：24 列，同源+同形+同名形态，固定词 cnt，变化轴 bon、dep、fnd、ins、loa、wea × 当期、近1月、近12月、近3月，例 dep_cnt_cur
  - G04：24 列，同源+同形+同名形态，固定词 txn，变化轴 bon、dep、fnd、ins、loa、wea × 当期、近1月、近12月、近3月，例 dep_txn_cur
  - G05：6 列，同源+同形+同名形态，固定词 is、hold，变化轴 bon、dep、fnd、ins、loa、wea，例 is_hold_dep
  - G06：6 列，同源+同形+同名形态，固定词 is、hold、12m，变化轴 bon、dep、fnd、ins、loa、wea，例 is_hold_dep_12m
  - G07：4 列，同源+同形，固定词 无，变化轴 —，例 cust_name
  - G08：2 列，同源+同名形态，固定词 region，变化轴 lvl、name，例 region_name

## 数据检查
- 还没有记录数据检查：以上全部只是静态证据

## 下一步
- 看列清单（可按来源表、转换类型、用法筛）：`--stage fields --from ods_cust --usage join`；加 `--json` 拿原始记录
- 看单列全部证据：`--stage inspect --field F012`；看族候选成员：`--stage inspect --family G01`
