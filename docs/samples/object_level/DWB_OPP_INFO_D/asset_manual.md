# 资产说明书：DWB_OPP_INFO_D

> 状态：**已验证**｜第 1 轮｜生成时间 2026-12-28 10:00｜没有提醒

目标表：`dws.dwb_opp_info_d`（机会点信息日表）
基于知识草稿（分析时间 2026-01-01 00:00:00）；行数 120

## 一句话
这是关于「机会点」的日度快照表：每个机会点在每个数据日期一行，记录它的名称、客户、产品、金额、阶段和状态。

## 一行是什么
- 类型：**观测**｜关于：机会点
- 粒度键：opp_id, data_date｜数据验证：成立（C001）
- 时间口径：按日快照；每日重写当天分区（data_date 由批次变量 P_CYCLE_ID 生成）｜更新频率：每日
- 确认程度：数据验证过（C001）｜依据：DDL 主键 (data_date, opp_id)；DDL：PARTITION BY RANGE (data_date)；每日重写当天分区（写入方式 TRUNCATE PARTITION）…

## 取数规则
| 必带条件 | 为什么必带 | 涉及的列 |
|---|---|---|
| `data_date = '<数据日期>'` | 按日分区，取数必须限定数据日期 | data_date |
- 分区：按 `data_date` 取数；取最新：取 data_date 的最大值；数据范围：现有数据 2026-12-18
- 数据新鲜度：每日加工
- 计数与加总：一行是机会点 × 日；数机会点个数要限定一个数据日期；按客户汇总金额前先确认客户号取的是本表的（方案表里的客户号是副本，见对象说明书）
- 依据：粒度键 (opp_id, data_date)

## 加工事实（这张表自己的情况，工具从知识草稿取）
- 目标表：`dws.dwb_opp_info_d`｜写入：分区全量（分区级覆写（TRUNCATE PARTITION），分区条件：P_CUR）｜分区列：data_date｜DDL 主键：data_date, opp_id
- 来源表：`ods.ods_cust_info`、`ods.ods_opp_info`
- 加工里的关联：
  - [main] INNER JOIN：ods.ods_opp_info.cust_id = ods.ods_cust_info.cust_id

## 列目录
### 按族
| 族 | 业务名 | 同义说法 | 含义 | 角色 | 列数 | 变化轴 | 单位 | 空值含义 | 确认程度 |
|---|---|---|---|---|---|---|---|---|---|
| P01 | 键与数据日期 |  | 机会点编号 + 数据日期唯一确定一行 | 关系 | 2 | — | — | — | 数据验证过（C001） |
| P05 | 关联对象 |  | 属于哪个客户、谁负责、来自哪张审批单（直接创建的为空） | 关系 | 3 | — | — | apply_no 为空表示这个机会点不是审批转来的，是直接创建的 | 从草稿事实得出 |
| P02 | 基本信息 |  | 机会点自身的名称、产品、预计成交日期与阶段代码 | 维度 | 4 | — | — | — | 从草稿事实得出 |
| P04 | 机会点金额 |  | 机会点的金额（当期快照） | 度量 | 1 | — | 元 | — | 从草稿事实得出 |
| P03 | 阶段与状态 |  | 阶段代码、状态代码翻译成中文 | 属性 | 2 | — | — | — | 从草稿事实得出 |
| P06 | 客户名称副本 |  | 从客户表带出的客户名称；归客户对象所有，这里只是副本 | 属性 | 1 | — | — | — | 从草稿事实得出 |
| P07 | 技术列 |  | 加工留痕，不进业务语义 | 审计 | 1 | — | — | — | 从草稿事实得出 |

### 逐列明细
| 编号 | 列名 | 中文名 | 类型 | 角色 | 族 | 全链路 | 物理来源 | 可空 | 数据（画像/取值） |
|---|---|---|---|---|---|---|---|---|---|
| F001 | opp_id | 机会点编号 | VARCHAR(32) | 关系 | P01 | 全链路直取 | ods_opp_info.opp_id | 非空 | 标识｜notnull=120, distinct=120, len_min=7, len_avg=7, len_max=7, blank=0, null_rate=0 |
| F002 | opp_name | 机会点名称 | VARCHAR(256) | 属性 | P02 | 全链路直取 | ods_opp_info.opp_name | 可空 | 标识｜notnull=120, distinct=120, len_min=13, len_avg=13, len_max=13, blank=0, null_rate=0 |
| F003 | cust_id | 客户ID | VARCHAR(64) | 关系 | P05 | 全链路直取 | ods_opp_info.cust_id | 非空 | 标识｜notnull=120, distinct=53, len_min=5, len_avg=5, len_max=5, blank=0, null_rate=0 |
| F004 | cust_name | 客户名称 | VARCHAR(128) | 属性 | P06 | 全链路直取 | ods_cust_info.cust_name | 可空 | 标识｜notnull=120, distinct=53, len_min=6, len_avg=6, len_max=6, blank=0, null_rate=0 |
| F005 | prod_code | 产品代码 | VARCHAR(8) | 维度 | P02 | 全链路直取 | ods_opp_info.prod_code | 可空 | 枚举｜notnull=120, distinct=5, len_min=2, len_avg=2.8, len_max=3, blank=0, null_rate=0 |
| F006 | opp_amt | 机会点金额 | DECIMAL(20,2) | 度量 | P04 | 全链路直取 | ods_opp_info.opp_amt | 可空 | 度量｜notnull=120, distinct=97, min=120000, max=2940000, zero=0, neg=0, null_rate=0 |
| F007 | stage_code | 阶段代码 | VARCHAR(8) | 维度 | P02 | 全链路直取 | ods_opp_info.stage_code | 可空 | 枚举｜notnull=120, distinct=4, len_min=2, len_avg=2, len_max=2, blank=0, null_rate=0 |
| F008 | stage_name | 阶段名称 | VARCHAR(32) | 属性 | P03 | 有加工 | ods_opp_info.stage_code | 可空 | 枚举｜notnull=120, distinct=4, len_min=4, len_avg=4, len_max=4, blank=0, null_rate=0 |
| F009 | status_name | 状态 | VARCHAR(16) | 属性 | P03 | 有加工 | ods_opp_info.status | 可空 | 枚举｜notnull=120, distinct=3, len_min=2, len_avg=2.3, len_max=3, blank=0, null_rate=0 |
| F010 | manager_id | 客户经理ID | VARCHAR(32) | 关系 | P05 | 全链路直取 | ods_opp_info.manager_id | 可空 | 枚举｜notnull=120, distinct=8, len_min=3, len_avg=3, len_max=3, blank=0, null_rate=0 |
| F011 | apply_no | 来源审批单号 | VARCHAR(32) | 关系 | P05 | 全链路直取 | ods_opp_info.apply_no | 可空 | 标识｜notnull=58, distinct=55, len_min=9, len_avg=9, len_max=9, blank=0, null_rate=0.5167 |
| F012 | expect_date | 预计成交日期 | DATE | 维度 | P02 | 全链路直取 | ods_opp_info.expect_date | 可空 | 时间｜notnull=120, distinct=84, min=2027-01-01, max=2027-06-28, null_rate=0 |
| F013 | data_date | 数据日期 | DATE | 维度 | P01 | 常量/变量 | 常量/变量 | 非空 | 常量｜notnull=120, distinct=1, min=2026-12-18, max=2026-12-18, null_rate=0 |
| F014 | etl_time | 加工时间 | TIMESTAMP | 审计 | P07 | 常量/变量 | 常量/变量 | 可空 | 常量｜notnull=120, distinct=1, min=2026-12-18 02:30:00, max=2026-12-18 02:30:00, null_rate=0 |

## 度量口径
### 度量
| 度量 | 定义 | 算法模板 | 过滤 | 时间窗 | 能否加总 | 单位 | 确认程度 |
|---|---|---|---|---|---|---|---|
| 机会点金额 | 机会点的金额（当期快照） | a.opp_amt | 只取 del_flag = '0' 的机会点 | 当期 | 跨机会点、跨客户可加；同一机会点跨数据日期不可加（每日都是全量快照） | 元 | 从草稿事实得出 |

### 枚举
| 枚举 | 列 | 取值 | 确认程度 |
|---|---|---|---|
| 阶段名称 | stage_name | 初步接触、需求确认、方案报价、商务谈判、未知 | 从草稿事实得出 |
| 状态 | status_name | 进行中、已赢、已输、未知 | 从草稿事实得出 |

### 分类规则
- 无

## 依据与数据检查
- 粒度键唯一性：成立（C001）｜行数 120｜检查 2 笔：成立 2｜不成立 0｜其余只留证或判不了
- C002 唯一性（opp_id, data_date）：粒度键（opp_id, data_date）唯一吗——工具按说明书声明起草｜主张 `key_cnt = row_cnt` → 成立
- C001 唯一性（opp_id, data_date）：粒度键唯一吗（每行对应唯一的一个业务对象）｜主张 `key_cnt = row_cnt` → 成立

## 矛盾提示
- 无
