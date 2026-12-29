# 资产说明书：DWB_OPP_FCST_M

> 状态：**已验证**｜第 1 轮｜生成时间 2026-12-28 10:00｜没有提醒

目标表：`dws.dwb_opp_fcst_m`（机会点预测月表）
基于知识草稿（分析时间 2026-01-01 00:00:00）；行数 663

## 一句话
这是关于「机会点预测」的日度快照表：每个机会点在每个预测月份、每个数据日期一行，记录预测的金额与数量。

## 一行是什么
- 类型：**观测**｜关于：机会点预测
- 粒度键：opp_id, fcst_month, data_date｜数据验证：成立（C001）
- 时间口径：按日快照；每日重写当天分区。每一行是对未来某个月的预测｜更新频率：每日
- 确认程度：数据验证过（C001）｜依据：DDL 主键 (data_date, fcst_month, opp_id)；DDL：PARTITION BY RANGE (data_date)；每日重写当天分区（写入方式 TRUNCATE PARTITION）…

## 取数规则
| 必带条件 | 为什么必带 | 涉及的列 |
|---|---|---|
| `data_date = '<数据日期>'` | 按日分区，取数必须限定数据日期 | data_date |
- 分区：按 `data_date` 取数；取最新：取 data_date 的最大值；数据范围：现有数据 2026-12-18
- 数据新鲜度：每日加工
- 计数与加总：一行是机会点 × 预测月份；一个机会点有 6 行。按机会点汇总要先按机会点收拢；有 3 行挂不到机会点（见对象说明书）
- 依据：粒度键 (opp_id, fcst_month, data_date)

## 加工事实（这张表自己的情况，工具从知识草稿取）
- 目标表：`dws.dwb_opp_fcst_m`｜写入：分区全量（分区级覆写（TRUNCATE PARTITION），分区条件：P_CUR）｜分区列：data_date｜DDL 主键：data_date, fcst_month, opp_id
- 来源表：`ods.ods_opp_fcst`
- 加工里没有关联（单表加工）

## 列目录
### 按族
| 族 | 业务名 | 同义说法 | 含义 | 角色 | 列数 | 变化轴 | 单位 | 空值含义 | 确认程度 |
|---|---|---|---|---|---|---|---|---|---|
| P01 | 键与数据日期 |  | 机会点编号 + 预测月份 + 数据日期唯一确定一行 | 关系 | 3 | — | — | — | 数据验证过（C001） |
| P03 | 预测版本 |  | 这一版预测的版本号与预测日期 | 维度 | 2 | — | — | — | 从草稿事实得出 |
| P02 | 预测度量 |  | 对某个月预测的金额与数量（按机会点、月份汇总） | 度量 | 2 | — | 元 / 件 | — | 从草稿事实得出 |
| P04 | 技术列 |  | 加工留痕，不进业务语义 | 审计 | 1 | — | — | — | 从草稿事实得出 |

### 逐列明细
| 编号 | 列名 | 中文名 | 类型 | 角色 | 族 | 全链路 | 物理来源 | 可空 | 数据（画像/取值） |
|---|---|---|---|---|---|---|---|---|---|
| F001 | opp_id | 机会点编号 | VARCHAR(32) | 关系 | P01 | 全链路直取 | ods_opp_fcst.opp_id | 非空 | 文本｜notnull=663, distinct=113, len_min=7, len_avg=7, len_max=7, blank=0, null_rate=0 |
| F002 | fcst_month | 预测月份 | VARCHAR(6) | 关系 | P01 | 全链路直取 | ods_opp_fcst.fcst_month | 非空 | 枚举｜notnull=663, distinct=6, len_min=6, len_avg=6, len_max=6, blank=0, null_rate=0 |
| F003 | fcst_amt | 预测金额 | DECIMAL(20,2) | 度量 | P02 | 有加工 | ods_opp_fcst.fcst_amt | 可空 | 度量｜notnull=663, distinct=50, min=1000, max=50000, zero=0, neg=0, null_rate=0 |
| F004 | fcst_qty | 预测数量 | DECIMAL(20,2) | 度量 | P02 | 有加工 | ods_opp_fcst.fcst_qty | 可空 | 度量｜notnull=663, distinct=20, min=1, max=20, zero=0, neg=0, null_rate=0 |
| F005 | fcst_version | 预测版本 | INTEGER | 度量 | P03 | 有加工 | ods_opp_fcst.fcst_version | 可空 | 度量｜notnull=663, distinct=2, min=1, max=2, zero=0, neg=0, null_rate=0 |
| F006 | fcst_date | 预测日期 | DATE | 维度 | P03 | 有加工 | ods_opp_fcst.fcst_date | 可空 | 时间｜notnull=663, distinct=7, min=2026-12-01, max=2026-12-07, null_rate=0 |
| F007 | data_date | 数据日期 | DATE | 维度 | P01 | 常量/变量 | 常量/变量 | 非空 | 常量｜notnull=663, distinct=1, min=2026-12-18, max=2026-12-18, null_rate=0 |
| F008 | etl_time | 加工时间 | TIMESTAMP | 审计 | P04 | 常量/变量 | 常量/变量 | 可空 | 常量｜notnull=663, distinct=1, min=2026-12-18 02:30:00, max=2026-12-18 02:30:00, null_rate=0 |

## 度量口径
### 度量
| 度量 | 定义 | 算法模板 | 过滤 | 时间窗 | 能否加总 | 单位 | 确认程度 |
|---|---|---|---|---|---|---|---|
| 预测金额 | 某机会点在某个月的预测金额 | SUM(f.fcst_amt) | 只取 del_flag = '0' 的预测明细 | 预测月份 fcst_month | 跨机会点、跨预测月份可加；同一机会点同一月份跨数据日期不可加 | 元 | 从草稿事实得出 |
| 预测数量 | 某机会点在某个月的预测数量 | SUM(f.fcst_qty) | — | 预测月份 fcst_month | 跨机会点、跨预测月份可加 | 件 | 从草稿事实得出 |

### 枚举
- 无

### 分类规则
- 无

## 依据与数据检查
- 粒度键唯一性：成立（C001）｜行数 663｜检查 2 笔：成立 2｜不成立 0｜其余只留证或判不了
- C002 唯一性（opp_id, fcst_month, data_date）：粒度键（opp_id, fcst_month, data_date）唯一吗——工具按说明书声明起草｜主张 `key_cnt = row_cnt` → 成立
- C001 唯一性（opp_id, fcst_month, data_date）：粒度键唯一吗（每行对应唯一的一个业务对象）｜主张 `key_cnt = row_cnt` → 成立

## 矛盾提示
- 无
