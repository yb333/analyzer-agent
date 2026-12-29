# 语义证据概要：DIM_CUSTOMER

## 资产（事实）
- 目标表：`dws.dim_customer`（客户维表）
- 归属：项目 P_CUST / 业务责任人 zhang_san / 分层 DIM / 数据源 CRM_ODS
- 写入形态：增量（MERGE INTO（增量合并/upsert））
- 调度：知识草稿里没有 LTS 调度信息
- 分区：无/未知｜分布键：cust_id
- 证据完备度：DDL 有 / DQ 无 / 步骤 1 个 / 目标表 6 列

## 步骤与取数事实
- step_1 → dws.dim_customer（目标表）｜MERGE INTO，条件 f.cust_id = t.cust_id
  - 摘要：从 ods.ods_cust_info，过滤 c.del_flag = '0'。 包含赋值：固定值。 写入 dws.dim_customer
  - 过滤：WHERE c.del_flag = '0'

## 列的构成（事实）
- 按全链路：全链路直取 5 · 常量/变量 1
- 按加工类型：直取 5 · 常量/变量 1
- 加工发生的位置：step_1 1
- 按来源表：ods.ods_cust_info（5 列） · 常量/变量（1 列）
- 全链路直取的列（含义不在本资产定义，是借来的）：cust_id, cust_name, cust_type, region_id, manager_id
- 出现在关联条件里的列：无
- 按类型族：string 5 · datetime 1
- 常量/变量列：etl_time=CURRENT_TIMESTAMP

## 键与约束（事实）
- DDL 主键：cust_id｜唯一键：无｜非空列：cust_id
- 质量规则：未提供 DQ 制品

## 关联（事实：主查询、CTE、子查询里的全部关联）
- 无

## 工具线索（仅供参考，可能不准——怎么归族、每列是什么角色、一行是什么，由你判断）
- 行类型线索：object（依据：MERGE 更新（按主键合并，不留历史）；粒度键不含时间列）
- 被键/分组点名的列 [cust_id]：DDL 主键
- step_1 是 MERGE 写入：ON 条件在该步 SQL 原文里（`--stage inspect --step step_1`）
- 关系 3（指向谁：值是另一个对象的标识——出现在关联条件里、名字像 xxx_id）：cust_id, region_id, manager_id
- 维度 1（属于哪一类：取值有限、有码表，用来分组筛选（时间列也算））：cust_type
- 属性 1（主体自身的描述内容：名称、地址、日期、备注——不是指向谁、不是分类、不是多少）：cust_name
- 审计 1（加工过程留下的技术字段：常量 / 批次变量、列名像审计列）：etl_time
- 名字同干的列（骨架里已预填成族，业务名和含义留给你写）：cust → cust_id, cust_name, cust_type
- 归族按业务概念归（同一个概念的码值 + 名称、同一个主题的一组属性），**不要按列顺序切**；族的角色不用写，由成员列的角色推出来

## 数据检查
- 已记录 1 笔检查（成立 1｜不成立 0｜其余只留证或判不了），行数 未取到——明细见 `verification_report.md`

