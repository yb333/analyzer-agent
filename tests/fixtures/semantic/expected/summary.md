# 语义证据概要：DWB_CUST_ASSET_D

## 资产
- 目标表：`dws.dwb_cust_asset_d`（客户资产日表）
- 归属：项目 P_CUST_ASSET / 业务责任人 li_si / 分层 DWB / 数据源 DWS_EDW
- 写入形态：分区全量（分区级覆写（TRUNCATE PARTITION），分区条件：P_CUR）
- 调度：daily（cron `0 30 2 * * ?`，任务 TASK_DWB_CUST_ASSET_D_F）
- 分区：RANGE data_date｜分布键：cust_id｜唯一键：(cert_no, data_date)
- 证据完备度：DDL 有 / DQ 有 / 字段 132 列，族 8 个，覆盖 114 列

## 骨架候选
- 身份候选 [cust_id, data_date]：依据 质量规则唯一检查、DDL 主键（DDL 主键；质量规则 DQ_0001）→ 坐实
- 身份候选 [cert_no, data_date]：依据 质量规则唯一检查、DDL 唯一键（DDL 唯一键；质量规则 DQ_0002）→ 坐实
- 身份候选 [region_id]：依据 窗口函数分区列（窗口分区列（bal_rank_in_region））→ 存疑
- 时间字段：join_date, first_txn_date, last_txn_date, data_date, etl_time
- 度量候选：123 列
- 引用候选（出现在关联条件里）：cust_id, region_id
- 技术列候选：etl_cycle, etl_time, data_src, del_flag

## 族（同一来源、同一表达式模板、同一命名形态聚在一起）
| 族 | 列数 | 依据 | 坐实 | 固定词 / 变化轴 | 来源表 | 例 |
|---|---|---|---|---|---|---|
| G01 | 24 | same_origin+same_shape+same_naming | 是 | avg / bon、dep、fnd、ins、loa、wea、当期、近1月、近12月、近3月 | ods.ods_acct_balance_di | 存款户均余额-当期 |
| G02 | 24 | same_origin+same_shape+same_naming | 是 | bal / bon、dep、fnd、ins、loa、wea、当期、近1月、近12月、近3月 | ods.ods_acct_balance_di | 存款余额-当期 |
| G03 | 24 | same_origin+same_shape+same_naming | 是 | cnt / bon、dep、fnd、ins、loa、wea、当期、近1月、近12月、近3月 | ods.ods_acct_balance_di | 存款账户数-当期 |
| G04 | 24 | same_origin+same_shape+same_naming | 是 | txn / bon、dep、fnd、ins、loa、wea、当期、近1月、近12月、近3月 | ods.ods_acct_balance_di | 存款交易笔数-当期 |
| G05 | 6 | same_origin+same_shape+same_naming | 是 | is、hold / bon、dep、fnd、ins、loa、wea | ods.ods_acct_balance_di | 是否持有存款 |
| G06 | 6 | same_origin+same_shape+same_naming | 是 | is、hold、12m / bon、dep、fnd、ins、loa、wea | ods.ods_acct_balance_di | 近12月是否持有存款 |
| G07 | 4 | same_origin+same_shape | 是 |  / — | ods.ods_cust_info_di | 客户名称 |
| G08 | 2 | same_origin+same_naming | 是 | region / lvl、name | ods.dim_region | 区域名称 |

## 例外（归不进族的列，共 18 列）
| 编号 | 列名 | 中文名 | 类型 | 转换 | 来源表 |
|---|---|---|---|---|---|
| F001 | cust_id | 客户ID | VARCHAR(64) | direct | ods.ods_acct_balance_di |
| F002 | region_id | 区域编码 | VARCHAR(16) | direct | ods.ods_cust_info_di |
| F005 | cust_type_name | 客户类型名称 | VARCHAR(16) | pivot | ods.ods_cust_info_di |
| F010 | join_date | 开户日期 | DATE | aggregate | ods.ods_cust_info_di |
| F119 | cust_lvl | 客户等级 | VARCHAR(2) | pivot | ods.ods_acct_balance_di |
| F120 | is_risk_cust | 是否风险客户 | CHAR(1) | pivot | ods.ods_acct_balance_di |
| F121 | first_txn_date | 首次交易日期 | DATE | aggregate | ods.ods_acct_balance_di |
| F122 | last_txn_date | 最近交易日期 | DATE | aggregate | ods.ods_acct_balance_di |
| F123 | bal_rank_in_region | 区域内余额排名 | INTEGER | window | ods.ods_acct_balance_di, ods.ods_cust_info_di |
| F124 | contact_phone | 联系电话 | VARCHAR(128) | aggregate | ods.ods_acct_balance_di |
| F125 | acct_cnt | 账户总数 | BIGINT | aggregate | ods.ods_acct_balance_di |
| F126 | tot_bal | 总余额 | DECIMAL(20,2) | pivot | ods.ods_acct_balance_di |
| F127 | overdue_loa_bal | 逾期30天以上贷款余额 | DECIMAL(20,2) | pivot | ods.ods_acct_balance_di |
| F128 | data_date | 数据日期 | DATE | value | 常量 |
| F129 | etl_cycle | 加工批次 | VARCHAR(16) | value | 常量 |
| F130 | etl_time | 加工时间 | TIMESTAMP | value | 常量 |
| F131 | data_src | 数据来源系统 | VARCHAR(32) | value | 常量 |
| F132 | del_flag | 删除标志 | CHAR(1) | value | 常量 |

## 关联
- step_1 INNER JOIN：a.cust_id = c.cust_id（ods.ods_acct_balance_di ↔ ods.ods_cust_info_di；落到目标表的字段：cust_id）
- step_2 INNER JOIN：t.region_id = r.region_id（dws.tmp_cust_asset_detail ↔ ods.dim_region；落到目标表的字段：region_id）

## 约束与资格
- 主键：cust_id, data_date｜非空：cust_id, data_date, region_id
- 质量规则 DQ_0001 客户资产主键唯一性检查［唯一性/高］（唯一列：cust_id, data_date）：`SELECT cust_id, data_date FROM dws.dwb_cust_asset_d GROUP BY cust_id, data_date HAVING COUNT(*) > 1`
- 质量规则 DQ_0002 证件号唯一性检查［唯一性/高］（唯一列：cert_no, data_date）：`SELECT cert_no, data_date FROM dws.dwb_cust_asset_d WHERE data_date = '20261218' GROUP BY cert_no, data_date HAVING COUNT(*) > 1`
- 质量规则 DQ_0003 客户名称非空检查［非空/中］：`SELECT cust_id, data_date FROM dws.dwb_cust_asset_d WHERE cust_name IS NULL`
- step_2 资格：t.stat_cycle IN ('CUR', 'M1', 'M3', 'M12')

## 数据证据
- 尚未回填：剖析脚本尚未执行，所有判断目前只有静态证据

## 下一步
- 看族的成员与表达式：`--stage inspect --family G01`；看单列全部证据：`--stage inspect --field F012`
- 起草卡时每个字段恰好归一处：骨架、某个族、或例外；确认程度只能写 proposal / static
