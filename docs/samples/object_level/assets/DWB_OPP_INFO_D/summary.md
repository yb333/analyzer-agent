# 语义证据概要：DWB_OPP_INFO_D

## 资产（事实）
- 目标表：`dws.dwb_opp_info_d`（机会点信息日表）
- 归属：项目 P_OPP / 业务责任人 zhang_san / 分层 DWB / 数据源 CRM_ODS
- 写入形态：分区全量（分区级覆写（TRUNCATE PARTITION），分区条件：P_CUR）
- 调度：知识草稿里没有 LTS 调度信息
- 分区：RANGE data_date｜分布键：opp_id
- 证据完备度：DDL 有 / DQ 无 / 步骤 1 个 / 目标表 14 列

## 步骤与取数事实
- step_1 → dws.dwb_opp_info_d（目标表）｜TRUNCATE PARTITION，条件 P_CUR
  - 摘要：从 ods.ods_opp_info，过滤 a.del_flag = '0'。 关联 ods_cust_info 带出 cust_name； 包含条件取值、赋值：固定值。 写入 dws.dwb_opp_info_d
  - 过滤：WHERE a.del_flag = '0'

## 列的构成（事实）
- 按全链路：全链路直取 10 · 有加工 2 · 常量/变量 2
- 按加工类型：直取 10 · 条件/兜底/其它加工 2 · 常量/变量 2
- 加工发生的位置：step_1 4
- 按来源表：ods.ods_opp_info（11 列） · 常量/变量（2 列） · ods.ods_cust_info（1 列）
- 全链路直取的列（含义不在本资产定义，是借来的）：opp_id, opp_name, cust_id, cust_name, prod_code, opp_amt, stage_code, manager_id, apply_no, expect_date
- 出现在关联条件里的列：cust_id
- 按类型族：string 10 · date 2 · number 1 · datetime 1
- 常量/变量列：data_date=TO_DATE('${P_CYCLE_ID}', 'YYYYMMDD') · etl_time=CURRENT_TIMESTAMP

## 键与约束（事实）
- DDL 主键：data_date, opp_id｜唯一键：无｜非空列：cust_id, data_date, opp_id
- 质量规则：未提供 DQ 制品

## 关联（事实：主查询、CTE、子查询里的全部关联）
- step_1 [main] INNER JOIN：ods.ods_opp_info.cust_id = ods.ods_cust_info.cust_id

## 工具线索（仅供参考，可能不准——怎么归族、每列是什么角色、一行是什么，由你判断）
- 行类型线索：observation（依据：粒度键含时间列；写入方式=全量/分区覆写（每个周期重写一份）；该时间列是表的分区列）
- 被键/分组点名的列 [data_date, opp_id]：DDL 主键
- 列名形态线索：标识 6 · 描述 4 · 时间 2 · 度量 1 · 技术 1

## 数据检查
- 已记录 1 笔检查（成立 1｜不成立 0｜其余只留证或判不了），行数 未取到——明细见 `verification_report.md`

