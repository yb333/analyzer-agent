# 语义证据概要：DWB_OPP_FCST_M

## 资产（事实）
- 目标表：`dws.dwb_opp_fcst_m`（机会点预测月表）
- 归属：项目 P_OPP / 业务责任人 zhang_san / 分层 DWB / 数据源 CRM_ODS
- 写入形态：分区全量（分区级覆写（TRUNCATE PARTITION），分区条件：P_CUR）
- 调度：知识草稿里没有 LTS 调度信息
- 分区：RANGE data_date｜分布键：opp_id
- 证据完备度：DDL 有 / DQ 无 / 步骤 1 个 / 目标表 8 列

## 步骤与取数事实
- step_1 → dws.dwb_opp_fcst_m（目标表）｜TRUNCATE PARTITION，条件 P_CUR
  - 摘要：从 ods.ods_opp_fcst，过滤 f.del_flag = '0'。 包含聚合、赋值：固定值。 写入 dws.dwb_opp_fcst_m
  - 过滤：WHERE f.del_flag = '0'｜分组：f.opp_id、f.fcst_month

## 列的构成（事实）
- 按全链路：有加工 4 · 全链路直取 2 · 常量/变量 2
- 按加工类型：直取 2 · 聚合/透视 4 · 常量/变量 2
- 加工发生的位置：step_1 6
- 按来源表：ods.ods_opp_fcst（6 列） · 常量/变量（2 列）
- 全链路直取的列（含义不在本资产定义，是借来的）：opp_id, fcst_month
- 出现在关联条件里的列：无
- 按类型族：number 3 · string 2 · date 2 · datetime 1
- 常量/变量列：data_date=TO_DATE('${P_CYCLE_ID}', 'YYYYMMDD') · etl_time=CURRENT_TIMESTAMP

## 键与约束（事实）
- DDL 主键：data_date, fcst_month, opp_id｜唯一键：无｜非空列：data_date, fcst_month, opp_id
- 质量规则：未提供 DQ 制品

## 关联（事实：主查询、CTE、子查询里的全部关联）
- 无

## 工具线索（仅供参考，可能不准——怎么归族、每列是什么角色、一行是什么，由你判断）
- 行类型线索：observation（依据：粒度键含时间列；写入方式=全量/分区覆写（每个周期重写一份））
- 被键/分组点名的列 [fcst_month, opp_id]：GROUP BY 分组列（step_1 GROUP BY）
- 关系 2（指向谁：值是另一个对象的标识——出现在关联条件里、名字像 xxx_id）：opp_id, fcst_month
- 维度 2（属于哪一类：取值有限、有码表，用来分组筛选（时间列也算））：fcst_date, data_date
- 度量 3（可以加总的数：聚合 / 透视 / 窗口加工出来的，或名字像金额数量）：fcst_amt, fcst_qty, fcst_version
- 审计 1（加工过程留下的技术字段：常量 / 批次变量、列名像审计列）：etl_time
- 归族按业务概念归（同一个概念的码值 + 名称、同一个主题的一组属性），**不要按列顺序切**；族的角色不用写，由成员列的角色推出来

## 数据检查
- 已记录 1 笔检查（成立 1｜不成立 0｜其余只留证或判不了），行数 未取到——明细见 `verification_report.md`

