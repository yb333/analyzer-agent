# 资产说明书：DWB_OPP_PLAN_D

> 状态：**已验证**｜第 1 轮｜生成时间 2026-12-28 10:00｜没有提醒

目标表：`dws.dwb_opp_plan_d`（机会点方案日表）
基于知识草稿（分析时间 2026-01-01 00:00:00）；行数 180

## 一句话
这是关于「机会点方案」的日度快照表：每个机会点方案在每个数据日期一行，记录它属于哪个机会点、方案名称、金额与状态。

## 一行是什么
- 类型：**观测**｜关于：机会点方案
- 粒度键：plan_id, data_date｜数据验证：成立（C001）
- 时间口径：按日快照；每日重写当天分区｜更新频率：每日
- 确认程度：数据验证过（C001）｜依据：DDL 主键 (data_date, plan_id)；DDL：PARTITION BY RANGE (data_date)；每日重写当天分区（写入方式 TRUNCATE PARTITION）…

## 取数规则
| 必带条件 | 为什么必带 | 涉及的列 |
|---|---|---|
| `data_date = '<数据日期>'` | 按日分区，取数必须限定数据日期 | data_date |
- 分区：按 `data_date` 取数；取最新：取 data_date 的最大值；数据范围：现有数据 2026-12-18
- 数据新鲜度：每日加工
- 计数与加总：一行是一个方案；一个机会点可以有多个方案，按机会点汇总金额时不能直接带本表（会按方案数重复）
- 依据：粒度键 (plan_id, data_date)

## 加工事实（这张表自己的情况，工具从知识草稿取）
- 目标表：`dws.dwb_opp_plan_d`｜写入：分区全量（分区级覆写（TRUNCATE PARTITION），分区条件：P_CUR）｜分区列：data_date｜DDL 主键：data_date, plan_id
- 来源表：`ods.ods_opp_info`、`ods.ods_opp_plan`
- 加工里的关联：
  - [main] INNER JOIN：ods.ods_opp_plan.opp_id = ods.ods_opp_info.opp_id

## 列目录
### 按族
| 族 | 业务名 | 同义说法 | 含义 | 角色 | 列数 | 变化轴 | 单位 | 空值含义 | 确认程度 |
|---|---|---|---|---|---|---|---|---|---|
| P01 | 键与数据日期 |  | 方案ID + 数据日期唯一确定一行 | 关系 | 2 | — | — | — | 数据验证过（C001） |
| P05 | 所属机会点 |  | 这个方案挂在哪个机会点上（一个机会点可以有多个方案） | 关系 | 1 | — | — | — | 从草稿事实得出 |
| P06 | 引用副本 |  | 机会点名称和客户号是带出来的副本；机会点名称归机会点对象所有，客户号归客户对象所有。客户号是建方案时记下的，机会点转派客户后不会更新 | 关系 | 2 | — | — | — | 从草稿事实得出 |
| P03 | 方案金额 |  | 方案的金额 | 度量 | 1 | — | 元 | — | 从草稿事实得出 |
| P02 | 方案内容 |  | 方案自己的名称、版本、生效日期 | 属性 | 3 | — | — | — | 从草稿事实得出 |
| P04 | 方案状态 |  | 方案状态代码翻译成中文 | 属性 | 1 | — | — | — | 从草稿事实得出 |
| P07 | 技术列 |  | 加工留痕，不进业务语义 | 审计 | 1 | — | — | — | 从草稿事实得出 |

### 逐列明细
| 编号 | 列名 | 中文名 | 类型 | 角色 | 族 | 全链路 | 物理来源 | 可空 | 数据（画像/取值） |
|---|---|---|---|---|---|---|---|---|---|
| F001 | plan_id | 方案ID | VARCHAR(32) | 关系 | P01 | 全链路直取 | ods_opp_plan.plan_id | 非空 | 标识｜notnull=180, distinct=180, len_min=6, len_avg=6, len_max=6, blank=0, null_rate=0 |
| F002 | opp_id | 机会点编号 | VARCHAR(32) | 关系 | P05 | 全链路直取 | ods_opp_plan.opp_id | 非空 | 标识｜notnull=180, distinct=92, len_min=7, len_avg=7, len_max=7, blank=0, null_rate=0 |
| F003 | opp_name | 机会点名称 | VARCHAR(256) | 属性 | P06 | 全链路直取 | ods_opp_info.opp_name | 可空 | 标识｜notnull=180, distinct=92, len_min=13, len_avg=13, len_max=13, blank=0, null_rate=0 |
| F004 | cust_id | 客户ID | VARCHAR(64) | 关系 | P06 | 全链路直取 | ods_opp_plan.cust_id | 可空 | 枚举｜notnull=180, distinct=48, len_min=5, len_avg=5, len_max=5, blank=0, null_rate=0 |
| F005 | plan_name | 方案名称 | VARCHAR(256) | 属性 | P02 | 全链路直取 | ods_opp_plan.plan_name | 可空 | 标识｜notnull=180, distinct=180, len_min=6, len_avg=6, len_max=6, blank=0, null_rate=0 |
| F006 | plan_amt | 方案金额 | DECIMAL(20,2) | 度量 | P03 | 全链路直取 | ods_opp_plan.plan_amt | 可空 | 度量｜notnull=180, distinct=72, min=10000, max=800000, zero=0, neg=0, null_rate=0 |
| F007 | plan_status_name | 方案状态 | VARCHAR(16) | 属性 | P04 | 有加工 | ods_opp_plan.plan_status | 可空 | 枚举｜notnull=180, distinct=3, len_min=2, len_avg=2.7, len_max=3, blank=0, null_rate=0 |
| F008 | plan_ver | 方案版本 | INTEGER | 属性 | P02 | 全链路直取 | ods_opp_plan.plan_ver | 可空 | 枚举｜notnull=180, distinct=3, min=1, max=3, zero=0, neg=0, null_rate=0 |
| F009 | eff_date | 生效日期 | DATE | 维度 | P02 | 全链路直取 | ods_opp_plan.eff_date | 可空 | 时间｜notnull=180, distinct=3, min=2027-01-01, max=2027-03-01, null_rate=0 |
| F010 | data_date | 数据日期 | DATE | 维度 | P01 | 常量/变量 | 常量/变量 | 非空 | 常量｜notnull=180, distinct=1, min=2026-12-18, max=2026-12-18, null_rate=0 |
| F011 | etl_time | 加工时间 | TIMESTAMP | 审计 | P07 | 常量/变量 | 常量/变量 | 可空 | 常量｜notnull=180, distinct=1, min=2026-12-18 02:30:00, max=2026-12-18 02:30:00, null_rate=0 |

## 度量口径
### 度量
| 度量 | 定义 | 算法模板 | 过滤 | 时间窗 | 能否加总 | 单位 | 确认程度 |
|---|---|---|---|---|---|---|---|
| 方案金额 | 方案的金额（当期快照） | p.plan_amt | 只取 del_flag = '0' 的方案 | 当期 | 跨方案可加；同一方案跨数据日期不可加 | 元 | 从草稿事实得出 |

### 枚举
| 枚举 | 列 | 取值 | 确认程度 |
|---|---|---|---|
| 方案状态 | plan_status_name | 草稿、已提交、已确认、未知 | 从草稿事实得出 |

### 分类规则
- 无

## 依据与数据检查
- 粒度键唯一性：成立（C001）｜行数 180｜检查 2 笔：成立 2｜不成立 0｜其余只留证或判不了
- C002 唯一性（plan_id, data_date）：粒度键（plan_id, data_date）唯一吗——工具按说明书声明起草｜主张 `key_cnt = row_cnt` → 成立
- C001 唯一性（plan_id, data_date）：粒度键唯一吗（每行对应唯一的一个业务对象）｜主张 `key_cnt = row_cnt` → 成立

## 矛盾提示
- 无
