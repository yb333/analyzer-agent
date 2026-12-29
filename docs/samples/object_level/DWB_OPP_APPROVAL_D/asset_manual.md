# 资产说明书：DWB_OPP_APPROVAL_D

> 状态：**已验证**｜第 1 轮｜生成时间 2026-12-28 10:00｜没有提醒

目标表：`dws.dwb_opp_approval_d`（机会点审批表）
基于知识草稿（分析时间 2026-01-01 00:00:00）；行数 100

## 一句话
这是关于「机会点审批单」的日度快照表：每张审批单在每个数据日期一行，记录申请内容、审批结果，以及通过后转化出的机会点编号。

## 一行是什么
- 类型：**观测**｜关于：机会点审批单
- 粒度键：apply_no, data_date｜数据验证：成立（C001）
- 时间口径：按日快照；每日重写当天分区｜更新频率：每日
- 确认程度：数据验证过（C001）｜依据：DDL 主键 (apply_no, data_date)；DDL：PARTITION BY RANGE (data_date)；每日重写当天分区（写入方式 TRUNCATE PARTITION）…

## 取数规则
| 必带条件 | 为什么必带 | 涉及的列 |
|---|---|---|
| `data_date = '<数据日期>'` | 按日分区，取数必须限定数据日期 | data_date |
- 分区：按 `data_date` 取数；取最新：取 data_date 的最大值；数据范围：现有数据 2026-12-18
- 数据新鲜度：每日加工
- 计数与加总：一行是一张审批单；审批中、驳回的单子没有转化出机会点（opp_id 为空）
- 依据：粒度键 (apply_no, data_date)

## 加工事实（这张表自己的情况，工具从知识草稿取）
- 目标表：`dws.dwb_opp_approval_d`｜写入：分区全量（分区级覆写（TRUNCATE PARTITION），分区条件：P_CUR）｜分区列：data_date｜DDL 主键：apply_no, data_date
- 来源表：`ods.ods_opp_apply`
- 加工里没有关联（单表加工）

## 列目录
### 按族
| 族 | 业务名 | 同义说法 | 含义 | 角色 | 列数 | 变化轴 | 单位 | 空值含义 | 确认程度 |
|---|---|---|---|---|---|---|---|---|---|
| P01 | 键与数据日期 |  | 审批单号 + 数据日期唯一确定一行 | 关系 | 2 | — | — | — | 数据验证过（C001） |
| P05 | 回写的机会点编号 |  | 审批通过后转化出的机会点编号（回写）；一单拆成多个机会点时只回写第一个；审批中、驳回的为空 | 关系 | 1 | — | — | 为空表示尚未转化出机会点（审批中或被驳回） | 从草稿事实得出 |
| P02 | 申请内容 |  | 申请的是哪个客户、哪个产品、多少钱、什么时候提的 | 维度 | 3 | — | — | — | 从草稿事实得出 |
| P04 | 审批结果 |  | 审批状态代码与它的中文名，以及审批日期、审批人 | 维度 | 4 | — | — | 审批中的单子 approve_date 为空 | 从草稿事实得出 |
| P03 | 申请金额 |  | 申请的金额 | 度量 | 1 | — | 元 | — | 从草稿事实得出 |
| P06 | 技术列 |  | 加工留痕，不进业务语义 | 审计 | 1 | — | — | — | 从草稿事实得出 |

### 逐列明细
| 编号 | 列名 | 中文名 | 类型 | 角色 | 族 | 全链路 | 物理来源 | 可空 | 数据（画像/取值） |
|---|---|---|---|---|---|---|---|---|---|
| F001 | apply_no | 审批单号 | VARCHAR(32) | 关系 | P01 | 全链路直取 | ods_opp_apply.apply_no | 非空 | 标识｜notnull=100, distinct=100, len_min=9, len_avg=9, len_max=9, blank=0, null_rate=0 |
| F002 | cust_id | 客户ID | VARCHAR(64) | 关系 | P02 | 全链路直取 | ods_opp_apply.cust_id | 可空 | 枚举｜notnull=100, distinct=50, len_min=5, len_avg=5, len_max=5, blank=0, null_rate=0 |
| F003 | prod_code | 产品代码 | VARCHAR(8) | 维度 | P02 | 全链路直取 | ods_opp_apply.prod_code | 可空 | 枚举｜notnull=100, distinct=5, len_min=2, len_avg=2.8, len_max=3, blank=0, null_rate=0 |
| F004 | apply_amt | 申请金额 | DECIMAL(20,2) | 度量 | P03 | 全链路直取 | ods_opp_apply.apply_amt | 可空 | 度量｜notnull=100, distinct=75, min=20000, max=2000000, zero=0, neg=0, null_rate=0 |
| F005 | apply_date | 申请日期 | DATE | 维度 | P02 | 全链路直取 | ods_opp_apply.apply_date | 可空 | 时间｜notnull=100, distinct=28, min=2026-09-01, max=2026-12-28, null_rate=0 |
| F006 | approve_status | 审批状态代码 | VARCHAR(8) | 维度 | P04 | 全链路直取 | ods_opp_apply.approve_status | 可空 | 枚举｜notnull=100, distinct=3, len_min=1, len_avg=1, len_max=1, blank=0, null_rate=0 |
| F007 | approve_status_name | 审批状态 | VARCHAR(16) | 属性 | P04 | 有加工 | ods_opp_apply.approve_status | 可空 | 枚举｜notnull=100, distinct=3, len_min=2, len_avg=2.3, len_max=3, blank=0, null_rate=0 |
| F008 | approve_date | 审批日期 | DATE | 维度 | P04 | 全链路直取 | ods_opp_apply.approve_date | 可空 | 时间｜notnull=75, distinct=27, min=2026-10-01, max=2026-12-27, null_rate=0.25 |
| F009 | opp_id | 机会点编号 | VARCHAR(32) | 关系 | P05 | 全链路直取 | ods_opp_apply.opp_id | 可空 | 标识｜notnull=55, distinct=55, len_min=7, len_avg=7, len_max=7, blank=0, null_rate=0.45 |
| F010 | approve_user | 审批人 | VARCHAR(32) | 属性 | P04 | 全链路直取 | ods_opp_apply.approve_user | 可空 | 枚举｜notnull=100, distinct=5, len_min=3, len_avg=3, len_max=3, blank=0, null_rate=0 |
| F011 | data_date | 数据日期 | DATE | 维度 | P01 | 常量/变量 | 常量/变量 | 非空 | 常量｜notnull=100, distinct=1, min=2026-12-18, max=2026-12-18, null_rate=0 |
| F012 | etl_time | 加工时间 | TIMESTAMP | 审计 | P06 | 常量/变量 | 常量/变量 | 可空 | 常量｜notnull=100, distinct=1, min=2026-12-18 02:30:00, max=2026-12-18 02:30:00, null_rate=0 |

## 度量口径
### 度量
| 度量 | 定义 | 算法模板 | 过滤 | 时间窗 | 能否加总 | 单位 | 确认程度 |
|---|---|---|---|---|---|---|---|
| 申请金额 | 审批单申请的金额 | a.apply_amt | — | 当期 | 跨审批单可加；同一单跨数据日期不可加 | 元 | 从草稿事实得出 |

### 枚举
| 枚举 | 列 | 取值 | 确认程度 |
|---|---|---|---|
| 审批状态 | approve_status_name | 审批中、通过、驳回、未知 | 从草稿事实得出 |

### 分类规则
- 无

## 依据与数据检查
- 粒度键唯一性：成立（C001）｜行数 100｜检查 2 笔：成立 2｜不成立 0｜其余只留证或判不了
- C002 唯一性（apply_no, data_date）：粒度键（apply_no, data_date）唯一吗——工具按说明书声明起草｜主张 `key_cnt = row_cnt` → 成立
- C001 唯一性（apply_no, data_date）：粒度键唯一吗（每行对应唯一的一个业务对象）｜主张 `key_cnt = row_cnt` → 成立

## 矛盾提示
- 无
