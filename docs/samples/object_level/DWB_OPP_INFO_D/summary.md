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
- 关系 4（指向谁：值是另一个对象的标识——出现在关联条件里、名字像 xxx_id）：opp_id, cust_id, manager_id, apply_no
- 维度 4（属于哪一类：取值有限、有码表，用来分组筛选（时间列也算））：prod_code, stage_code, expect_date, data_date
- 度量 1（可以加总的数：聚合 / 透视 / 窗口加工出来的，或名字像金额数量）：opp_amt
- 属性 4（主体自身的描述内容：名称、地址、日期、备注——不是指向谁、不是分类、不是多少）：opp_name, cust_name, stage_name, status_name
- 审计 1（加工过程留下的技术字段：常量 / 批次变量、列名像审计列）：etl_time
- 名字同干的列（骨架里已预填成族，业务名和含义留给你写）：opp → opp_id, opp_name；cust → cust_id, cust_name；stage → stage_code, stage_name
- 归族按业务概念归（同一个概念的码值 + 名称、同一个主题的一组属性），**不要按列顺序切**；族的角色不用写，由成员列的角色推出来

## 数据检查
- 已记录 2 笔检查（成立 2｜不成立 0｜其余只留证或判不了），行数 120——明细见 `verification_report.md`

