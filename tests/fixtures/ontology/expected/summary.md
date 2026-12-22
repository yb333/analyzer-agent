# 语义证据概要：DWB_CUST_ASSET_D

## 资产（事实）
- 目标表：`dws.dwb_cust_asset_d`（客户资产日表）
- 归属：项目 P_CUST_ASSET / 业务责任人 li_si / 分层 DWB / 数据源 DWS_EDW
- 写入形态：分区全量（分区级覆写（TRUNCATE PARTITION），分区条件：P_CUR）
- 调度：cron `0 30 2 * * ?`，任务 TASK_DWB_CUST_ASSET_D_F
- 分区：RANGE data_date｜分布键：cust_id
- 证据完备度：DDL 有 / DQ 有 / 步骤 2 个 / 目标表 132 列

## 步骤与取数事实
- step_1 → dws.tmp_cust_asset_detail（中间表）｜TRUNCATE TABLE
  - 摘要：从 ods.ods_acct_balance_di，过滤 a.del_flag = '0'。 关联 ods_cust_info_di 带出 cust_name、cust_type、cert_no、region_id、branch_id、join_date； 覆盖写入 dws.tmp_cust_asset_detail
  - 过滤：WHERE a.del_flag = '0'
- step_2 → dws.dwb_cust_asset_d（目标表）｜TRUNCATE PARTITION，条件 P_CUR
  - 摘要：从 dws.tmp_cust_asset_detail，过滤 t.stat_cycle IN ('CUR', 'M1', 'M3', 'M12')。 关联 dim_region 带出 region_name、region_lvl； 包含聚合、行转列、赋值：固定值、窗口函数。 写入 dws.dwb_cust_asset_d
  - 过滤：WHERE t.stat_cycle IN ('CUR', 'M1', 'M3', 'M12')｜分组：t.cust_id、t.region_id、r.region_name、r.region_lvl

## 列的构成（事实）
- 按全链路：有加工 123 · 常量/变量 5 · 全链路直取 4
- 按加工类型：直取 4 · 聚合/透视 122 · 窗口 1 · 常量/变量 5
- 加工发生的位置：step_2 128
- 按来源表：ods.ods_acct_balance_di（117 列） · ods.ods_cust_info_di（7 列） · 常量/变量（5 列） · ods.dim_region（2 列） · ods.ods_acct_balance_di, ods.ods_cust_info_di（1 列）
- 全链路直取的列（含义不在本资产定义，是借来的）：cust_id, region_id, region_name, region_lvl
- 出现在关联条件里的列：cust_id, region_id
- 按类型族：number 100 · char1 14 · string 13 · date 4 · datetime 1
- 常量/变量列：data_date=TO_DATE('${P_CYCLE_ID}', 'YYYYMMDD') · etl_cycle='${P_CYCLE_ID}' · etl_time=CURRENT_TIMESTAMP · data_src='DWS_EDW' · del_flag='0'

## 键与约束（事实）
- DDL 主键：cust_id, data_date｜唯一键：(cert_no, data_date)｜非空列：cust_id, data_date, region_id
- 质量规则 DQ_0001 客户资产主键唯一性检查［唯一性/高］：`SELECT cust_id, data_date FROM dws.dwb_cust_asset_d GROUP BY cust_id, data_date HAVING COUNT(*) > 1`
- 质量规则 DQ_0002 证件号唯一性检查［唯一性/高］：`SELECT cert_no, data_date FROM dws.dwb_cust_asset_d WHERE data_date = '20261218' GROUP BY cert_no, data_date HAVING COUNT(*) > 1`
- 质量规则 DQ_0003 客户名称非空检查［非空/中］：`SELECT cust_id, data_date FROM dws.dwb_cust_asset_d WHERE cust_name IS NULL`

## 关联（事实：主查询、CTE、子查询里的全部关联）
- step_1 [main] INNER JOIN：ods.ods_acct_balance_di.cust_id = ods.ods_cust_info_di.cust_id
- step_2 [main] INNER JOIN：dws.tmp_cust_asset_detail.region_id = ods.dim_region.region_id

## 工具线索（仅供参考，可能不准——怎么归族、每列是什么角色、一行是什么，由你判断）
- 行类型线索：observation（依据：粒度键含时间列；写入方式=全量/分区覆写（每个周期重写一份）；该时间列是表的分区列）
- 被键/分组点名的列 [cust_id, data_date]：DDL 主键
- 被键/分组点名的列 [cust_id, region_id, region_lvl, region_name]：GROUP BY 分组列（step_2 GROUP BY）
- 被键/分组点名的列 [cert_no, data_date]：DDL 唯一键
- 称主键/唯一的质量规则 DQ_0001 客户资产主键唯一性检查：`SELECT cust_id, data_date FROM dws.dwb_cust_asset_d GROUP BY cust_id, data_date HAVING COUNT(*) > 1`（是哪几列由你读）
- 称主键/唯一的质量规则 DQ_0002 证件号唯一性检查：`SELECT cert_no, data_date FROM dws.dwb_cust_asset_d WHERE data_date = '20261218' GROUP BY cert_no, data_date HAVING COUNT(*) > 1`（是哪几列由你读）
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
- 看列清单（可按来源表、加工类型、全链路、用法筛）：`--stage fields --from ods_cust --usage join`；加 `--json` 拿原始记录
- 看单列全部证据：`--stage inspect --field F012`；看族候选成员：`--stage inspect --family G01`；看某一步：`--stage inspect --step step_1`
- 读得差不多就写说明书：把 manual_skeleton.json 另存为 manual.json，按 `--stage schema` 填五个要素，每条信息带依据；写完 `--stage validate`
