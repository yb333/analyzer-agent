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
- 表达式模板相同的列 6 组、共 109 列（同一个模板换参数；只是事实，怎么归族由你判断）：
  - T01：24 列，例 dep_avg_cur（`--stage inspect --template T01`）
  - T02：24 列，例 dep_bal_cur（`--stage inspect --template T02`）
  - T03：24 列，例 dep_cnt_cur（`--stage inspect --template T03`）
  - T04：24 列，例 dep_txn_cur（`--stage inspect --template T04`）
  - T05：7 列，例 is_hold_dep_12m（`--stage inspect --template T05`）
  - T06：6 列，例 is_hold_dep（`--stage inspect --template T06`）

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
- 关系 4（指向谁：值是另一个对象的标识——出现在关联条件里、名字像 xxx_id）：cust_id, region_id, cert_no, branch_id
- 维度 7（属于哪一类：取值有限、有码表，用来分组筛选（时间列也算））：cust_type, region_lvl, join_date, cust_lvl, first_txn_date, last_txn_date, data_date
- 标签 13（加工规则打上的判定结果：名字像 is_/flag_/ind，值是 Y/N、0/1 这类——不管是谁加工的，带过来也算）：is_hold_dep, is_hold_wea, is_hold_fnd, is_hold_loa, is_hold_ins, is_hold_bon, is_hold_dep_12m, is_hold_wea_12m, is_hold_fnd_12m, is_hold_loa_12m, is_hold_ins_12m, is_hold_bon_12m, is_risk_cust
- 度量 100（可以加总的数：聚合 / 透视 / 窗口加工出来的，或名字像金额数量）：dep_bal_cur, dep_bal_m1, dep_bal_m3, dep_bal_m12, dep_cnt_cur, dep_cnt_m1, dep_cnt_m3, dep_cnt_m12, dep_txn_cur, dep_txn_m1, dep_txn_m3, dep_txn_m12, dep_avg_cur, dep_avg_m1, dep_avg_m3, dep_avg_m12, wea_bal_cur, wea_bal_m1, wea_bal_m3, wea_bal_m12, wea_cnt_cur, wea_cnt_m1, wea_cnt_m3, wea_cnt_m12, wea_txn_cur, wea_txn_m1, wea_txn_m3, wea_txn_m12, wea_avg_cur, wea_avg_m1, wea_avg_m3, wea_avg_m12, fnd_bal_cur, fnd_bal_m1, fnd_bal_m3, fnd_bal_m12, fnd_cnt_cur, fnd_cnt_m1, fnd_cnt_m3, fnd_cnt_m12 …
- 属性 4（主体自身的描述内容：名称、地址、日期、备注——不是指向谁、不是分类、不是多少）：cust_name, cust_type_name, region_name, contact_phone
- 审计 4（加工过程留下的技术字段：常量 / 批次变量、列名像审计列）：etl_cycle, etl_time, data_src, del_flag
- 名字同干的列（骨架里已预填成族，业务名和含义留给你写）：cust → cust_id, cust_name, cust_type, cust_type_name, cust_lvl；region → region_id, region_name, region_lvl
- 归族按业务概念归（同一个概念的码值 + 名称、同一个主题的一组属性），**不要按列顺序切**；族的角色不用写，由成员列的角色推出来

## 数据检查
- 还没有记录数据检查：以上全部只是静态证据

