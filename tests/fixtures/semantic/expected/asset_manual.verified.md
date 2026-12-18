# 资产说明书（语义视角·初稿）：DWB_CUST_ASSET_D

> 状态：**已验证**｜第 1 轮｜生成时间 <T>｜形式校验通过

**一句话**：这是关于「客户」的日度观测表：每个客户在每个数据日期一行，汇总其各产品的余额、账户数、交易笔数与持有情况。

## 抬头
- 目标表：`dws.dwb_cust_asset_d`（客户资产日表）
- 归属：项目 P_CUST_ASSET｜业务责任人 li_si｜分层 DWB
- 写入：分区全量｜调度：daily（0 30 2 * * ?）

## 事件或观测
- 一行是：**观测**｜时间口径：按日；每日重写当天分区（data_date 由批次变量 P_CYCLE_ID 生成）｜确认程度：数据坐实
- 粒度键：cust_id, data_date｜依据：DDL 主键 (cust_id, data_date)，质量规则 DQ_0001 也查它；写入方式：每日 TRUNCATE PARTITION 重写；data_date 是分区列，值来自批次变量

## 对象
| 对象 | 这张表与它的关系 | 身份字段 | 确认程度 | 依据 |
|---|---|---|---|---|
| 客户 | 这张表是关于它的记录 | cust_id | 数据坐实 | 主键含 cust_id；质量规则 DQ_0001 唯一检查；cust_id 是分布键 |
| 区域 | 这张表引用它 | region_id | 静态坐实 | INNER JOIN ods.dim_region；region_id 非空 |

## 属性
| 名称 | 角色 | 定义 | 变化轴 | 覆盖的列 | 确认程度 |
|---|---|---|---|---|---|
| 各产品户均余额 | 度量 | 按产品 × 统计口径的户均余额（AVG） | 产品（存款/理财/基金/贷款/保险/债券） × 时间口径（当期/近1月/近3月/近12月） | 族 G01（24 列）：dep_avg_cur, dep_avg_m1, dep_avg_m3, dep_avg_m12, wea_avg_cur, wea_avg_m1, wea_avg_m3, wea_avg_m12, fnd_avg_cur, fnd_avg_m1, fnd_avg_m3, fnd_avg_m12 …（共 24 列） | 静态坐实 |
| 各产品余额 | 度量 | 按产品 × 统计口径汇总的账户余额（SUM） | 产品（存款/理财/基金/贷款/保险/债券） × 时间口径（当期/近1月/近3月/近12月） | 族 G02（24 列）：dep_bal_cur, dep_bal_m1, dep_bal_m3, dep_bal_m12, wea_bal_cur, wea_bal_m1, wea_bal_m3, wea_bal_m12, fnd_bal_cur, fnd_bal_m1, fnd_bal_m3, fnd_bal_m12 …（共 24 列） | 静态坐实 |
| 各产品账户数 | 度量 | 按产品 × 统计口径的去重账户数（COUNT DISTINCT） | 产品（存款/理财/基金/贷款/保险/债券） × 时间口径（当期/近1月/近3月/近12月） | 族 G03（24 列）：dep_cnt_cur, dep_cnt_m1, dep_cnt_m3, dep_cnt_m12, wea_cnt_cur, wea_cnt_m1, wea_cnt_m3, wea_cnt_m12, fnd_cnt_cur, fnd_cnt_m1, fnd_cnt_m3, fnd_cnt_m12 …（共 24 列） | 静态坐实 |
| 各产品交易笔数 | 度量 | 按产品 × 统计口径的账户记录数（COUNT） | 产品（存款/理财/基金/贷款/保险/债券） × 时间口径（当期/近1月/近3月/近12月） | 族 G04（24 列）：dep_txn_cur, dep_txn_m1, dep_txn_m3, dep_txn_m12, wea_txn_cur, wea_txn_m1, wea_txn_m3, wea_txn_m12, fnd_txn_cur, fnd_txn_m1, fnd_txn_m3, fnd_txn_m12 …（共 24 列） | 静态坐实 |
| 区域内余额排名 | 度量 | 区域内按当期总余额降序排名 | — | bal_rank_in_region | 提议 |
| 账户总数 | 度量 | 去重账户数 | — | acct_cnt | 静态坐实 |
| 总余额 | 度量 | 当期全部产品余额之和 | — | tot_bal | 静态坐实 |
| 逾期贷款余额 | 度量 | 逾期 30 天以上的贷款余额 | — | overdue_loa_bal | 静态坐实 |
| 客户类型名称 | 分类 | 客户类型代码翻译：P→个人、C→企业，其余→未知 | — | cust_type_name | 静态坐实 |
| 客户等级 | 分类 | 按当期总余额分档：≥500 万 A、≥100 万 B、>0 C、其余 D | — | cust_lvl | 静态坐实 |
| 是否持有各产品（当期） | 标志 | 当期该产品有账户记 1，否则 0 | 产品 | 族 G05（6 列）：is_hold_dep, is_hold_wea, is_hold_fnd, is_hold_loa, is_hold_ins, is_hold_bon | 静态坐实 |
| 近 12 月是否持有各产品 | 标志 | 近 12 月任一统计口径有该产品账户记 1，否则 0 | 产品 | 族 G06（6 列）：is_hold_dep_12m, is_hold_wea_12m, is_hold_fnd_12m, is_hold_loa_12m, is_hold_ins_12m, is_hold_bon_12m | 静态坐实 |
| 是否风险客户 | 标志 | risk_flag = 1 记 Y，否则 N | — | is_risk_cust | 静态坐实 |
| 开户日期 | 时间 | 客户最早开户日期 | — | join_date | 静态坐实 |
| 首次/最近交易日期 | 时间 | 客户首次与最近交易日期 | — | first_txn_date, last_txn_date | 静态坐实 |
| 客户基本信息（借来的） | 描述 | 从客户基本信息表带出的属性，归客户对象所有；证件号加密 | — | cust_name, cust_type, cert_no, branch_id | 静态坐实 |
| 区域信息（借来的） | 描述 | 从区域维表带出的属性，归区域对象所有 | — | region_name, region_lvl | 静态坐实 |
| 联系电话 | 描述 | 优先手机号，其次固话，最后 N/A；加密列 | — | contact_phone | 提议 |
| （技术列） | 技术 | 审计、批次、常量列，不进本体 | — | etl_cycle, etl_time, data_src, del_flag | 静态坐实 |

## 关系
| 指向 | 连接字段 | 基数 | 必有 | 确认程度 | 依据 |
|---|---|---|---|---|---|
| 区域 | region_id | n:1 | 是 | 数据坐实 | INNER JOIN ods.dim_region ON t.region_id = r.region_id；region_id 非空 |

## 枚举
| 枚举 | 取值 | 依据 | 确认程度 |
|---|---|---|---|
| 客户类型名称（cust_type_name） | 个人、企业 | 逻辑声明 | 静态坐实 |
| 客户等级（实际取值）（cust_lvl） | A、B、C、D | 实际取值 | 静态坐实 |

## 约束
- [unique] (cust_id, data_date) 唯一（cust_id, data_date）｜数据坐实｜依据：DDL 主键；质量规则 DQ_0001
- [unique] (cert_no, data_date) 唯一（cert_no, data_date）｜数据坐实｜依据：DDL 唯一键；质量规则 DQ_0002
- [not_null] 客户名称非空（cust_name）｜数据坐实｜依据：质量规则 DQ_0003
- [other] 客户等级按当期总余额阈值分档（cust_lvl）｜静态坐实｜依据：CASE 表达式里的阈值

## 证据与待裁决
### 数据检查
- 共 10 笔检查｜行数 400｜所声明粒度键 唯一成立｜状态 已验证
- C001 行数：范围内的总行数（基础画像脚本 S001） → 400 行
- C002 基础画像：全列基础画像（基础画像脚本 S002 起，共 7 条） → 画像 528 个列指标
- C003 唯一性（cust_id, data_date）：每个客户每个日期一行吗（粒度） → 成立（400 个不同键 / 400 行）
- C004 唯一性（cert_no, data_date）：同一日期下证件号唯一吗（质量规则 DQ_0002 的声明） → 成立（400 个不同键 / 400 行）
- C005 实际取值（cust_type_name）：客户类型名称的实际取值（核对逻辑里的 个人/企业/未知） → 取值 企业、个人
- C006 实际取值（cust_lvl）：客户等级是按阈值分的，看实际取值有哪些 → 取值 A、D、C、B
- C007 非空（cust_name）：客户名称真的非空吗（质量规则 DQ_0003 的声明） → 成立
- C008 非空（contact_phone）：联系电话是不是每行都有（决定它算不算必有属性） → 不成立
- C009 引用完整性（region_id）：每个区域编码都能在区域维表里找到吗 → 成立
- C010 留证：留证：各区域等级分布（给待裁决里「等级是否与区域相关」作材料） → 留证

### 待裁决
- [疑问] 区域内余额排名依赖区域内其他客户的余额，是否算客户自身的业务属性（bal_rank_in_region）
- [疑问] 联系电话约一成客户为空（数据检查 C008）：不是必有属性；是否按个人敏感属性治理需人定（contact_phone）

