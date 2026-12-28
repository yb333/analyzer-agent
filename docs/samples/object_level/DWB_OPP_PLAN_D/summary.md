# 语义证据概要：DWB_OPP_PLAN_D

## 资产（事实）
- 目标表：`dws.dwb_opp_plan_d`（机会点方案日表）
- 归属：项目 P_OPP / 业务责任人 zhang_san / 分层 DWB / 数据源 CRM_ODS
- 写入形态：分区全量（分区级覆写（TRUNCATE PARTITION），分区条件：P_CUR）
- 调度：知识草稿里没有 LTS 调度信息
- 分区：RANGE data_date｜分布键：plan_id
- 证据完备度：DDL 有 / DQ 无 / 步骤 1 个 / 目标表 11 列

## 步骤与取数事实
- step_1 → dws.dwb_opp_plan_d（目标表）｜TRUNCATE PARTITION，条件 P_CUR
  - 摘要：从 ods.ods_opp_plan，过滤 p.del_flag = '0'。 关联 ods_opp_info 带出 opp_name； 包含条件取值、赋值：固定值。 写入 dws.dwb_opp_plan_d
  - 过滤：WHERE p.del_flag = '0'

## 列的构成（事实）
- 按全链路：全链路直取 8 · 常量/变量 2 · 有加工 1
- 按加工类型：直取 8 · 条件/兜底/其它加工 1 · 常量/变量 2
- 加工发生的位置：step_1 3
- 按来源表：ods.ods_opp_plan（8 列） · 常量/变量（2 列） · ods.ods_opp_info（1 列）
- 全链路直取的列（含义不在本资产定义，是借来的）：plan_id, opp_id, opp_name, cust_id, plan_name, plan_amt, plan_ver, eff_date
- 出现在关联条件里的列：opp_id
- 按类型族：string 6 · number 2 · date 2 · datetime 1
- 常量/变量列：data_date=TO_DATE('${P_CYCLE_ID}', 'YYYYMMDD') · etl_time=CURRENT_TIMESTAMP

## 键与约束（事实）
- DDL 主键：data_date, plan_id｜唯一键：无｜非空列：data_date, opp_id, plan_id
- 质量规则：未提供 DQ 制品

## 关联（事实：主查询、CTE、子查询里的全部关联）
- step_1 [main] INNER JOIN：ods.ods_opp_plan.opp_id = ods.ods_opp_info.opp_id

## 工具线索（仅供参考，可能不准——怎么归族、每列是什么角色、一行是什么，由你判断）
- 行类型线索：observation（依据：粒度键含时间列；写入方式=全量/分区覆写（每个周期重写一份）；该时间列是表的分区列）
- 被键/分组点名的列 [data_date, plan_id]：DDL 主键
- 列名形态线索：标识 3 · 描述 3 · 时间 2 · 度量 1 · 无 1 · 技术 1

## 数据检查
- 已记录 1 笔检查（成立 1｜不成立 0｜其余只留证或判不了），行数 未取到——明细见 `verification_report.md`

