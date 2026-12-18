# 资产说明书（语义视角·初稿）：DWB_CUST_ASSET_D

> 状态：**已验证**｜第 1 轮｜生成时间 <T>｜形式校验通过

**一句话**：这是关于「客户」的日度观测表：每个客户在每个数据日期一行，汇总其各产品的余额、账户数、交易笔数与持有情况。

## 抬头
- 目标表：`dws.dwb_cust_asset_d`（客户资产日表）
- 归属：项目 P_CUST_ASSET｜业务责任人 li_si｜分层 DWB
- 写入：分区全量｜调度：daily（0 30 2 * * ?）

## 事件或观测
- 一行是：**观测**｜时间口径：按日；每日重写当天分区（data_date 由批次变量 P_CYCLE_ID 生成）｜确认程度：数据坐实
- 粒度键：cust_id, data_date｜依据：身份候选依据：质量规则唯一检查、DDL 主键；粒度键含时间列；写入方式=全量/分区覆写（每个周期重写一份）…

## 对象
| 对象 | 这张表与它的关系 | 身份字段 | 确认程度 | 依据 |
|---|---|---|---|---|
| 客户 | 这张表是关于它的记录 | cust_id | 数据坐实 | 主键含 cust_id；质量规则 DQ_0001 唯一检查；分布键 |
| 区域 | 这张表引用它 | region_id | 静态坐实 | INNER JOIN ods.dim_region；region_id 非空 |

## 属性
| 名称 | 角色 | 定义 | 变化轴 | 覆盖的列 | 确认程度 |
|---|---|---|---|---|---|
| 各产品户均余额 | 度量 | 按产品 × 统计口径的户均余额（AVG） | bon、dep、fnd、ins、loa、wea × 当期、近1月、近12月、近3月 | 族 G01（24 列）：dep_avg_cur, dep_avg_m1, dep_avg_m3, dep_avg_m12, wea_avg_cur, wea_avg_m1, wea_avg_m3, wea_avg_m12, fnd_avg_cur, fnd_avg_m1, fnd_avg_m3, fnd_avg_m12 …（共 24 列） | 静态坐实 |
| 各产品余额 | 度量 | 按产品 × 统计口径汇总的账户余额（SUM） | bon、dep、fnd、ins、loa、wea × 当期、近1月、近12月、近3月 | 族 G02（24 列）：dep_bal_cur, dep_bal_m1, dep_bal_m3, dep_bal_m12, wea_bal_cur, wea_bal_m1, wea_bal_m3, wea_bal_m12, fnd_bal_cur, fnd_bal_m1, fnd_bal_m3, fnd_bal_m12 …（共 24 列） | 静态坐实 |
| 各产品账户数 | 度量 | 按产品 × 统计口径的去重账户数（COUNT DISTINCT） | bon、dep、fnd、ins、loa、wea × 当期、近1月、近12月、近3月 | 族 G03（24 列）：dep_cnt_cur, dep_cnt_m1, dep_cnt_m3, dep_cnt_m12, wea_cnt_cur, wea_cnt_m1, wea_cnt_m3, wea_cnt_m12, fnd_cnt_cur, fnd_cnt_m1, fnd_cnt_m3, fnd_cnt_m12 …（共 24 列） | 静态坐实 |
| 各产品交易笔数 | 度量 | 按产品 × 统计口径的账户记录数（COUNT） | bon、dep、fnd、ins、loa、wea × 当期、近1月、近12月、近3月 | 族 G04（24 列）：dep_txn_cur, dep_txn_m1, dep_txn_m3, dep_txn_m12, wea_txn_cur, wea_txn_m1, wea_txn_m3, wea_txn_m12, fnd_txn_cur, fnd_txn_m1, fnd_txn_m3, fnd_txn_m12 …（共 24 列） | 静态坐实 |
| 区域内余额排名 | 度量 | 区域内按当期总余额降序排名 | — | bal_rank_in_region | 提议 |
| 账户总数 | 度量 | 去重账户数 | — | acct_cnt | 提议 |
| 总余额 | 度量 | 当期全部产品余额之和 | — | tot_bal | 提议 |
| 逾期贷款余额 | 度量 | 逾期 30 天以上的贷款余额 | — | overdue_loa_bal | 提议 |
| 客户类型名称 | 分类 | 个人 / 企业（由客户类型代码翻译） | — | cust_type_name | 提议 |
| 客户等级 | 分类 | 按当期总余额阈值分 A/B/C/D | — | cust_lvl | 提议 |
| 是否持有各产品（当期） | 标志 | 有该产品的账户记 1，否则 0 | bon、dep、fnd、ins、loa、wea | 族 G05（6 列）：is_hold_dep, is_hold_wea, is_hold_fnd, is_hold_loa, is_hold_ins, is_hold_bon | 静态坐实 |
| 近 12 月是否持有各产品 | 标志 | 有该产品的账户记 1，否则 0 | bon、dep、fnd、ins、loa、wea | 族 G06（6 列）：is_hold_dep_12m, is_hold_wea_12m, is_hold_fnd_12m, is_hold_loa_12m, is_hold_ins_12m, is_hold_bon_12m | 静态坐实 |
| 是否风险客户 | 标志 | Y / N | — | is_risk_cust | 提议 |
| 开户日期 | 时间 | 客户最早开户日期 | — | join_date | 提议 |
| 首次交易日期 | 时间 | 客户首次交易日期 | — | first_txn_date | 提议 |
| 最近交易日期 | 时间 | 客户最近交易日期 | — | last_txn_date | 提议 |
| 客户基本信息（借来的） | 描述 | 从客户基本信息表带出的属性，归客户对象所有 | — | 族 G07（4 列）：cust_name, cust_type, cert_no, branch_id | 静态坐实 |
| 区域信息（借来的） | 描述 | 从区域维表带出的属性，归区域对象所有 | lvl、name | 族 G08（2 列）：region_name, region_lvl | 静态坐实 |
| 联系电话 | 描述 | 优先手机号，其次固话，最后 N/A；加密列 | — | contact_phone | 提议 |
| （技术列） | 技术 | 审计、批次、常量列，不进本体 | — | etl_cycle, etl_time, data_src, del_flag | 静态坐实 |

## 关系
| 指向 | 连接字段 | 基数 | 必有 | 确认程度 | 依据 |
|---|---|---|---|---|---|
| 区域 | region_id | n:1 | 是 | 数据坐实 | INNER JOIN ods.dim_region；region_id 非空 |

## 枚举
| 枚举 | 取值 | 依据 | 确认程度 |
|---|---|---|---|
| 客户类型名称（cust_type_name） | 个人、企业 | 逻辑声明 | 静态坐实 |
| 客户等级（实际取值）（cust_lvl） | A、B、C、D | 实际取值 | 静态坐实 |

## 约束
- [unique] (cust_id, data_date) 唯一（cust_id, data_date）｜数据坐实｜依据：DDL 主键；质量规则 DQ_0001
- [unique] (cert_no, data_date) 唯一（cert_no, data_date）｜数据坐实｜依据：DDL 唯一键
- [not_null] 这些列非空（cust_id, data_date, region_id）｜静态坐实｜依据：DDL NOT NULL

## 证据与待裁决
### 数据验证
- 范围 全表｜400 行｜必验项（全字段剖析 齐、粒度 齐）
- 粒度 (cust_id, data_date)：400 个不同键 / 400 行 → 唯一成立
- 粒度 (cert_no, data_date)：400 个不同键 / 400 行 → 唯一成立
- 粒度 (region_id)：7 个不同键 / 400 行 → 有重复，不成立
- 引用 R001（ods.ods_cust_info_di.cust_id）：孤儿行 0｜被引用键唯一：是
- 引用 R002（ods.dim_region.region_id）：孤儿行 0｜被引用键唯一：是

### 待裁决
- [疑问] 区域内余额排名是否算业务属性（它依赖区域内其他客户的余额）（bal_rank_in_region）

