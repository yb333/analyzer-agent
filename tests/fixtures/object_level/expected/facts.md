# 跨表事实：5 张表

> 工具从各表的资产说明书里拼出来的**事实**，不含判断。哪些表算同一个对象、用哪两列连、关系叫什么、基数是多少，由你判断，并用数据验证。

## 输入的表

| 表 | 主体 | 粒度键 | 目标表 | 写入 | 说明书 |
|---|---|---|---|---|---|
| DIM_CUSTOMER | 客户 | cust_id | dws.dim_customer | 增量 | verified（缺口 0｜提醒 0） |
| DWB_OPP_INFO_D | 机会点 | opp_id, data_date | dws.dwb_opp_info_d | 分区全量 | verified（缺口 0｜提醒 0） |
| DWB_OPP_PLAN_D | 机会点方案 | plan_id, data_date | dws.dwb_opp_plan_d | 分区全量 | verified（缺口 0｜提醒 0） |
| DWB_OPP_FCST_M | 机会点预测 | opp_id, fcst_month, data_date | dws.dwb_opp_fcst_m | 分区全量 | verified（缺口 0｜提醒 0） |
| DWB_OPP_APPROVAL_D | 机会点审批单 | apply_no, data_date | dws.dwb_opp_approval_d | 分区全量 | verified（缺口 0｜提醒 0） |

## 每张表说什么

### DIM_CUSTOMER
- 一句话：这是关于「客户」的当前态表：每个客户一行，记录其名称、类型、所属区域与客户经理。
- 主体：客户｜类型：对象当前态｜粒度键：cust_id（在粒度键里 = 这个组合在表里唯一）
- 目标表：`dws.dim_customer`｜写入：增量｜分区列：无｜DDL 主键：cust_id｜行数：未取到
- 时间口径：当前态（MERGE 按客户号合并，不留历史）｜更新频率：每日
- 计数注意：一行一个客户；按客户计数直接 COUNT(*)
- 族：P01 键（标识：cust_id）；P02 客户基本信息（描述：cust_name, cust_type）；P03 归属信息（描述：region_id, manager_id）；P04 技术列（技术：etl_time）
- 来源表：`ods.ods_cust_info`

### DWB_OPP_INFO_D
- 一句话：这是关于「机会点」的日度快照表：每个机会点在每个数据日期一行，记录它的名称、客户、产品、金额、阶段和状态。
- 主体：机会点｜类型：观测｜粒度键：opp_id, data_date（在粒度键里 = 这个组合在表里唯一）
- 目标表：`dws.dwb_opp_info_d`｜写入：分区全量｜分区列：data_date｜DDL 主键：data_date, opp_id｜行数：未取到
- 时间口径：按日快照；每日重写当天分区（data_date 由批次变量 P_CYCLE_ID 生成）｜更新频率：每日
- 必带条件：`data_date = '<数据日期>'`（按日分区，取数必须限定数据日期）
- 计数注意：一行是机会点 × 日；数机会点个数要限定一个数据日期；按客户汇总金额前先确认客户号取的是本表的（方案表里的客户号是副本，见对象说明书）
- 族：P01 键与数据日期（标识：opp_id, data_date）；P02 基本信息（描述：opp_name, prod_code, expect_date, stage_code）；P03 阶段与状态（分类：stage_name, status_name）；P04 机会点金额（度量：opp_amt）；P05 关联对象（描述：cust_id, manager_id, apply_no）；P06 客户名称副本（描述：cust_name）；P07 技术列（技术：etl_time）
- 来源表：`ods.ods_cust_info`、`ods.ods_opp_info`

### DWB_OPP_PLAN_D
- 一句话：这是关于「机会点方案」的日度快照表：每个机会点方案在每个数据日期一行，记录它属于哪个机会点、方案名称、金额与状态。
- 主体：机会点方案｜类型：观测｜粒度键：plan_id, data_date（在粒度键里 = 这个组合在表里唯一）
- 目标表：`dws.dwb_opp_plan_d`｜写入：分区全量｜分区列：data_date｜DDL 主键：data_date, plan_id｜行数：未取到
- 时间口径：按日快照；每日重写当天分区｜更新频率：每日
- 必带条件：`data_date = '<数据日期>'`（按日分区，取数必须限定数据日期）
- 计数注意：一行是一个方案；一个机会点可以有多个方案，按机会点汇总金额时不能直接带本表（会按方案数重复）
- 族：P01 键与数据日期（标识：plan_id, data_date）；P02 方案内容（描述：plan_name, plan_ver, eff_date）；P03 方案金额（度量：plan_amt）；P04 方案状态（分类：plan_status_name）；P05 所属机会点（标识：opp_id）；P06 引用副本（描述：opp_name, cust_id）；P07 技术列（技术：etl_time）
- 来源表：`ods.ods_opp_info`、`ods.ods_opp_plan`

### DWB_OPP_FCST_M
- 一句话：这是关于「机会点预测」的日度快照表：每个机会点在每个预测月份、每个数据日期一行，记录预测的金额与数量。
- 主体：机会点预测｜类型：观测｜粒度键：opp_id, fcst_month, data_date（在粒度键里 = 这个组合在表里唯一）
- 目标表：`dws.dwb_opp_fcst_m`｜写入：分区全量｜分区列：data_date｜DDL 主键：data_date, fcst_month, opp_id｜行数：未取到
- 时间口径：按日快照；每日重写当天分区。每一行是对未来某个月的预测｜更新频率：每日
- 必带条件：`data_date = '<数据日期>'`（按日分区，取数必须限定数据日期）
- 计数注意：一行是机会点 × 预测月份；一个机会点有 6 行。按机会点汇总要先按机会点收拢；有 3 行挂不到机会点（见对象说明书）
- 族：P01 键与数据日期（标识：opp_id, fcst_month, data_date）；P02 预测度量（度量：fcst_amt, fcst_qty）；P03 预测版本（描述：fcst_version, fcst_date）；P04 技术列（技术：etl_time）
- 来源表：`ods.ods_opp_fcst`

### DWB_OPP_APPROVAL_D
- 一句话：这是关于「机会点审批单」的日度快照表：每张审批单在每个数据日期一行，记录申请内容、审批结果，以及通过后转化出的机会点编号。
- 主体：机会点审批单｜类型：观测｜粒度键：apply_no, data_date（在粒度键里 = 这个组合在表里唯一）
- 目标表：`dws.dwb_opp_approval_d`｜写入：分区全量｜分区列：data_date｜DDL 主键：apply_no, data_date｜行数：未取到
- 时间口径：按日快照；每日重写当天分区｜更新频率：每日
- 必带条件：`data_date = '<数据日期>'`（按日分区，取数必须限定数据日期）
- 计数注意：一行是一张审批单；审批中、驳回的单子没有转化出机会点（opp_id 为空）
- 族：P01 键与数据日期（标识：apply_no, data_date）；P02 申请内容（描述：cust_id, prod_code, apply_date）；P03 申请金额（度量：apply_amt）；P04 审批结果（分类：approve_status, approve_status_name, approve_date, approve_user）；P05 回写的机会点编号（标识：opp_id）；P06 技术列（技术：etl_time）
- 来源表：`ods.ods_opp_apply`

## 按主体分组

- 客户：DIM_CUSTOMER
- 机会点：DWB_OPP_INFO_D
- 机会点方案：DWB_OPP_PLAN_D
- 机会点预测：DWB_OPP_FCST_M
- 机会点审批单：DWB_OPP_APPROVAL_D

## 同名列（一个列名出现在多张表里；技术列不列）

是不是同一个东西由你判断：物理来源相同是线索之一；不同源的要看含义，并用数据验证。快照表之间的关联通常还要带上数据日期。

### cust_id —— 4 张表（物理来源不同）

| 表 | 列编号 | 族 | 角色 | 在粒度键里 | 取数方式 | 物理来源 | 目标表 |
|---|---|---|---|---|---|---|---|
| DIM_CUSTOMER | F001 | P01 | 标识 | 是 | 全链路直取 | ods.ods_cust_info.cust_id | dws.dim_customer |
| DWB_OPP_INFO_D | F003 | P05 | 描述 | 否 | 全链路直取 | ods.ods_opp_info.cust_id | dws.dwb_opp_info_d |
| DWB_OPP_PLAN_D | F004 | P06 | 描述 | 否 | 全链路直取 | ods.ods_opp_plan.cust_id | dws.dwb_opp_plan_d |
| DWB_OPP_APPROVAL_D | F002 | P02 | 描述 | 否 | 全链路直取 | ods.ods_opp_apply.cust_id | dws.dwb_opp_approval_d |

### data_date —— 4 张表（物理来源不同）

| 表 | 列编号 | 族 | 角色 | 在粒度键里 | 取数方式 | 物理来源 | 目标表 |
|---|---|---|---|---|---|---|---|
| DWB_OPP_INFO_D | F013 | P01 | 标识 | 是 | 常量/变量 | 常量/变量 | dws.dwb_opp_info_d |
| DWB_OPP_PLAN_D | F010 | P01 | 标识 | 是 | 常量/变量 | 常量/变量 | dws.dwb_opp_plan_d |
| DWB_OPP_FCST_M | F007 | P01 | 标识 | 是 | 常量/变量 | 常量/变量 | dws.dwb_opp_fcst_m |
| DWB_OPP_APPROVAL_D | F011 | P01 | 标识 | 是 | 常量/变量 | 常量/变量 | dws.dwb_opp_approval_d |

### opp_id —— 4 张表（物理来源不同）

| 表 | 列编号 | 族 | 角色 | 在粒度键里 | 取数方式 | 物理来源 | 目标表 |
|---|---|---|---|---|---|---|---|
| DWB_OPP_INFO_D | F001 | P01 | 标识 | 是 | 全链路直取 | ods.ods_opp_info.opp_id | dws.dwb_opp_info_d |
| DWB_OPP_PLAN_D | F002 | P05 | 标识 | 否 | 全链路直取 | ods.ods_opp_plan.opp_id | dws.dwb_opp_plan_d |
| DWB_OPP_FCST_M | F001 | P01 | 标识 | 是 | 全链路直取 | ods.ods_opp_fcst.opp_id | dws.dwb_opp_fcst_m |
| DWB_OPP_APPROVAL_D | F009 | P05 | 标识 | 否 | 全链路直取 | ods.ods_opp_apply.opp_id | dws.dwb_opp_approval_d |

### apply_no —— 2 张表（物理来源不同）

| 表 | 列编号 | 族 | 角色 | 在粒度键里 | 取数方式 | 物理来源 | 目标表 |
|---|---|---|---|---|---|---|---|
| DWB_OPP_INFO_D | F011 | P05 | 描述 | 否 | 全链路直取 | ods.ods_opp_info.apply_no | dws.dwb_opp_info_d |
| DWB_OPP_APPROVAL_D | F001 | P01 | 标识 | 是 | 全链路直取 | ods.ods_opp_apply.apply_no | dws.dwb_opp_approval_d |

### cust_name —— 2 张表（物理来源相同）

| 表 | 列编号 | 族 | 角色 | 在粒度键里 | 取数方式 | 物理来源 | 目标表 |
|---|---|---|---|---|---|---|---|
| DIM_CUSTOMER | F002 | P02 | 描述 | 否 | 全链路直取 | ods.ods_cust_info.cust_name | dws.dim_customer |
| DWB_OPP_INFO_D | F004 | P06 | 描述 | 否 | 全链路直取 | ods.ods_cust_info.cust_name | dws.dwb_opp_info_d |

### manager_id —— 2 张表（物理来源不同）

| 表 | 列编号 | 族 | 角色 | 在粒度键里 | 取数方式 | 物理来源 | 目标表 |
|---|---|---|---|---|---|---|---|
| DIM_CUSTOMER | F005 | P03 | 描述 | 否 | 全链路直取 | ods.ods_cust_info.manager_id | dws.dim_customer |
| DWB_OPP_INFO_D | F010 | P05 | 描述 | 否 | 全链路直取 | ods.ods_opp_info.manager_id | dws.dwb_opp_info_d |

### opp_name —— 2 张表（物理来源相同）

| 表 | 列编号 | 族 | 角色 | 在粒度键里 | 取数方式 | 物理来源 | 目标表 |
|---|---|---|---|---|---|---|---|
| DWB_OPP_INFO_D | F002 | P02 | 描述 | 否 | 全链路直取 | ods.ods_opp_info.opp_name | dws.dwb_opp_info_d |
| DWB_OPP_PLAN_D | F003 | P06 | 描述 | 否 | 全链路直取 | ods.ods_opp_info.opp_name | dws.dwb_opp_plan_d |

### prod_code —— 2 张表（物理来源不同）

| 表 | 列编号 | 族 | 角色 | 在粒度键里 | 取数方式 | 物理来源 | 目标表 |
|---|---|---|---|---|---|---|---|
| DWB_OPP_INFO_D | F005 | P02 | 描述 | 否 | 全链路直取 | ods.ods_opp_info.prod_code | dws.dwb_opp_info_d |
| DWB_OPP_APPROVAL_D | F003 | P02 | 描述 | 否 | 全链路直取 | ods.ods_opp_apply.prod_code | dws.dwb_opp_approval_d |

## 同源列（列名不同，物理来源相同）

- 没有

## 加工里已关联的（某张表自己的加工，按哪两列关联过）

- DWB_OPP_INFO_D 的加工（main，INNER JOIN）：[main] INNER JOIN：ods.ods_opp_info.cust_id = ods.ods_cust_info.cust_id
  - 落到输入的表上：DWB_OPP_INFO_D.cust_id ↔ DIM_CUSTOMER.cust_id
- DWB_OPP_PLAN_D 的加工（main，INNER JOIN）：[main] INNER JOIN：ods.ods_opp_plan.opp_id = ods.ods_opp_info.opp_id
  - 落到输入的表上：DWB_OPP_PLAN_D.opp_id ↔ DWB_OPP_INFO_D.opp_id

## 枚举与状态取值

- DWB_OPP_INFO_D.stage_name 阶段名称：初步接触、需求确认、方案报价、商务谈判、未知
- DWB_OPP_INFO_D.status_name 状态：进行中、已赢、已输、未知
- DWB_OPP_PLAN_D.plan_status_name 方案状态：草稿、已提交、已确认、未知
- DWB_OPP_APPROVAL_D.approve_status_name 审批状态：审批中、通过、驳回、未知
