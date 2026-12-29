# 资产说明书：DIM_CUSTOMER

> 状态：**已验证**｜第 1 轮｜生成时间 2026-12-28 10:00｜没有提醒

目标表：`dws.dim_customer`（客户维表）
基于知识草稿（分析时间 2026-01-01 00:00:00）；行数 60

## 一句话
这是关于「客户」的当前态表：每个客户一行，记录其名称、类型、所属区域与客户经理。

## 一行是什么
- 类型：**对象当前态**｜关于：客户
- 粒度键：cust_id｜数据验证：成立（C001）
- 时间口径：当前态（MERGE 按客户号合并，不留历史）｜更新频率：每日
- 确认程度：数据验证过（C001）｜依据：DDL 主键 (cust_id)；MERGE 写入：按客户号合并，不留历史；C001：cust_id 唯一性成立（去重键数 = 行数）

## 取数规则
- 无必带条件
- 数据新鲜度：每日加工
- 计数与加总：一行一个客户；按客户计数直接 COUNT(*)
- 依据：粒度键 cust_id

## 加工事实（这张表自己的情况，工具从知识草稿取）
- 目标表：`dws.dim_customer`｜写入：增量（MERGE INTO（增量合并/upsert））｜分区列：无｜DDL 主键：cust_id
- 来源表：`ods.ods_cust_info`
- 加工里没有关联（单表加工）

## 列目录
### 按族
| 族 | 业务名 | 同义说法 | 含义 | 角色 | 列数 | 变化轴 | 单位 | 空值含义 | 确认程度 |
|---|---|---|---|---|---|---|---|---|---|
| P01 | 键 |  | 客户编号，唯一确定一行 | 关系 | 1 | — | — | — | 数据验证过（C001） |
| P03 | 归属信息 |  | 客户所属的区域与客户经理 | 关系 | 2 | — | — | — | 从草稿事实得出 |
| P02 | 客户基本信息 |  | 客户自身的名称与类型（P 个人 / C 企业）；归客户对象所有，本表就是它的主表 | 维度 | 2 | — | — | — | 从草稿事实得出 |
| P04 | 技术列 |  | 加工留痕，不进业务语义 | 审计 | 1 | — | — | — | 从草稿事实得出 |

### 逐列明细
| 编号 | 列名 | 中文名 | 类型 | 角色 | 族 | 全链路 | 物理来源 | 可空 | 数据（画像/取值） |
|---|---|---|---|---|---|---|---|---|---|
| F001 | cust_id | 客户ID | VARCHAR(64) | 关系 | P01 | 全链路直取 | ods_cust_info.cust_id | 非空 | 标识｜notnull=60, distinct=60, len_min=5, len_avg=5, len_max=5, blank=0, null_rate=0 |
| F002 | cust_name | 客户名称 | VARCHAR(128) | 属性 | P02 | 全链路直取 | ods_cust_info.cust_name | 可空 | 标识｜notnull=60, distinct=60, len_min=6, len_avg=6, len_max=6, blank=0, null_rate=0 |
| F003 | cust_type | 客户类型 | VARCHAR(8) | 维度 | P02 | 全链路直取 | ods_cust_info.cust_type | 可空 | 枚举｜notnull=60, distinct=2, len_min=1, len_avg=1, len_max=1, blank=0, null_rate=0 |
| F004 | region_id | 区域编码 | VARCHAR(16) | 关系 | P03 | 全链路直取 | ods_cust_info.region_id | 可空 | 枚举｜notnull=60, distinct=7, len_min=3, len_avg=3, len_max=3, blank=0, null_rate=0 |
| F005 | manager_id | 客户经理ID | VARCHAR(32) | 关系 | P03 | 全链路直取 | ods_cust_info.manager_id | 可空 | 枚举｜notnull=60, distinct=8, len_min=3, len_avg=3, len_max=3, blank=0, null_rate=0 |
| F006 | etl_time | 加工时间 | TIMESTAMP | 审计 | P04 | 常量/变量 | 常量/变量 | 可空 | 常量｜notnull=60, distinct=1, min=2026-12-18 02:30:00, max=2026-12-18 02:30:00, null_rate=0 |

## 度量口径
### 度量
| 度量 | 定义 | 算法模板 | 过滤 | 时间窗 | 能否加总 | 单位 | 确认程度 |
|---|---|---|---|---|---|---|---|
- 无

### 枚举
- 无

### 分类规则
- 无

## 依据与数据检查
- 粒度键唯一性：成立（C001）｜行数 60｜检查 2 笔：成立 2｜不成立 0｜其余只留证或判不了
- C002 唯一性（cust_id）：粒度键（cust_id）唯一吗——工具按说明书声明起草｜主张 `key_cnt = row_cnt` → 成立
- C001 唯一性（cust_id）：粒度键唯一吗（每行对应唯一的一个客户）｜主张 `key_cnt = row_cnt` → 成立

## 矛盾提示
- 无
