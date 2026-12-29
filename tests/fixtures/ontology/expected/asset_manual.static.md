# 资产说明书：DWB_CUST_ASSET_D

> 状态：**草稿**（粒度键还没用数据验证）｜第 1 轮｜生成时间 <T>｜没有提醒

目标表：`dws.dwb_cust_asset_d`（客户资产日表）
基于知识草稿（分析时间 2026-01-01 00:00:00）；行数 未取到

## 一句话
这是关于「客户」的日度观测表：每个客户在每个数据日期一行，汇总其各产品的余额、账户数、交易笔数与持有情况。

## 一行是什么
- 类型：**观测**｜关于：客户
- 粒度键：cust_id, data_date｜数据验证：未验证
- 时间口径：按日快照；每日重写当天分区（data_date 由批次变量 P_CYCLE_ID 生成）｜更新频率：每日（调度 cron 0 30 2 * * ?）
- 确认程度：从草稿事实得出｜依据：DDL 主键 (cust_id, data_date)；质量规则 DQ_0001 也查它；data_date 由批次变量生成…

## 取数规则
| 必带条件 | 为什么必带 | 涉及的列 |
|---|---|---|
| `data_date = '<数据日期>'` | 按日分区，取数必须限定数据日期 | data_date |
- 分区：按 `data_date` 取数；取最新：取 data_date 的最大值
- 计数与加总：一行是客户 × 日；按客户计数要先按 cust_id 去重
- 依据：粒度键 (cust_id, data_date)

## 加工事实（这张表自己的情况，工具从知识草稿取）
- 目标表：`dws.dwb_cust_asset_d`｜写入：分区全量（分区级覆写（TRUNCATE PARTITION），分区条件：P_CUR）｜分区列：data_date｜DDL 主键：cust_id, data_date
- 来源表：`ods.dim_region`、`ods.ods_acct_balance_di`、`ods.ods_cust_info_di`
- 加工里的关联：
  - [main] INNER JOIN：ods.ods_acct_balance_di.cust_id = ods.ods_cust_info_di.cust_id
  - [main] INNER JOIN：dws.tmp_cust_asset_detail.region_id = ods.dim_region.region_id

## 列目录
### 按族
| 族 | 业务名 | 同义说法 | 含义 | 角色 | 列数 | 变化轴 | 单位 | 空值含义 | 确认程度 |
|---|---|---|---|---|---|---|---|---|---|
| P01 | 键与数据日期 |  | 客户 + 数据日期唯一确定一行 | 关系 | 2 | — | — | — | 从草稿事实得出 |
| P02 | 区域信息（借来的） |  | 从区域维表带出的属性，归区域对象所有 | 关系 | 3 | — | — | — | 从草稿事实得出 |
| P10 | 客户类型名称 |  | 客户类型代码翻译：P→个人、C→企业，其余→未知 | 维度 | 1 | — | — | — | 从草稿事实得出 |
| P11 | 客户等级 |  | 按当期总余额分档：≥500 万 A、≥100 万 B、>0 C、其余 D | 维度 | 1 | — | — | — | 从草稿事实得出 |
| P13 | 日期 |  | 客户最早开户日期、首次与最近交易日期 | 维度 | 3 | — | — | — | 从草稿事实得出 |
| P08 | 是否持有各产品（当期） |  | 当期该产品有账户记 1，否则 0 | 标签 | 6 | 产品 | — | — | 从草稿事实得出 |
| P09 | 近 12 月是否持有各产品 |  | 近 12 月任一统计口径有该产品账户记 1，否则 0 | 标签 | 6 | 产品 | — | — | 从草稿事实得出 |
| P12 | 是否风险客户 |  | risk_flag = 1 记 Y，否则 N | 标签 | 1 | — | — | — | 从草稿事实得出 |
| P04 | 各产品余额 |  | 按产品 × 统计口径汇总的账户余额 | 度量 | 1 | 产品（存款/理财/基金/贷款/保险/债券） × 时间口径（当期/近1月/近3月/近12月） | 元 | — | 从草稿事实得出 |
| P05 | 各产品账户数 |  | 按产品 × 统计口径的去重账户数 | 度量 | 1 | 产品（存款/理财/基金/贷款/保险/债券） × 时间口径（当期/近1月/近3月/近12月） | 个 | — | 从草稿事实得出 |
| P06 | 各产品交易笔数 |  | 按产品 × 统计口径的账户记录数 | 度量 | 1 | 产品（存款/理财/基金/贷款/保险/债券） × 时间口径（当期/近1月/近3月/近12月） | 笔 | — | 从草稿事实得出 |
| P07 | 各产品户均余额 |  | 按产品 × 统计口径的户均余额 | 度量 | 1 | 产品（存款/理财/基金/贷款/保险/债券） × 时间口径（当期/近1月/近3月/近12月） | 元 | — | 从草稿事实得出 |
| P14 | 区域内余额排名 |  | 区域内按当期总余额降序排名 | 度量 | 1 | — | — | — | 从草稿事实得出 |
| P16 | 账户总数 |  | 去重账户数 | 度量 | 1 | — | 个 | — | 从草稿事实得出 |
| P17 | 总余额 |  | 当期全部产品余额之和 | 度量 | 1 | — | 元 | — | 从草稿事实得出 |
| P18 | 逾期贷款余额 |  | 逾期 30 天以上的贷款余额；少量负数是冲销 | 度量 | 1 | — | 元 | — | 从草稿事实得出 |
| P03 | 客户基本信息（借来的） |  | 从客户基本信息表带出的属性，归客户对象所有；证件号加密 | 属性 | 4 | — | — | — | 从草稿事实得出 |
| P15 | 联系电话 |  | 优先手机号，其次固话，最后 N/A；加密列 | 属性 | 1 | — | — | — | 从草稿事实得出 |
| P19 | 技术列 |  | 审计、批次、常量列，不进业务语义 | 审计 | 4 | — | — | — | 从草稿事实得出 |

### 逐列明细
| 编号 | 列名 | 中文名 | 类型 | 角色 | 族 | 全链路 | 物理来源 | 可空 | 数据（画像/取值） |
|---|---|---|---|---|---|---|---|---|---|
| F001 | cust_id | 客户ID | VARCHAR(64) | 关系 | P01 | 全链路直取 | ods_acct_balance_di.cust_id | 非空 | — |
| F002 | region_id | 区域编码 | VARCHAR(16) | 关系 | P02 | 全链路直取 | ods_cust_info_di.region_id | 非空 | — |
| F003 | cust_name | 客户名称 | VARCHAR(128) | 属性 | P03 | 有加工 | ods_cust_info_di.cust_name | 可空 | — |
| F004 | cust_type | 客户类型 | VARCHAR(8) | 维度 | P03 | 有加工 | ods_cust_info_di.cust_type | 可空 | — |
| F005 | cust_type_name | 客户类型名称 | VARCHAR(16) | 维度 | P10 | 有加工 | ods_cust_info_di.cust_type | 可空 | — |
| F006 | cert_no | 证件号码 | VARCHAR(32) | 属性 | P03 | 有加工 | ods_cust_info_di.cert_no | 可空 | — |
| F007 | region_name | 区域名称 | VARCHAR(128) | 属性 | P02 | 全链路直取 | dim_region.region_name | 可空 | — |
| F008 | region_lvl | 区域层级 | VARCHAR(8) | 维度 | P02 | 全链路直取 | dim_region.region_lvl | 可空 | — |
| F009 | branch_id | 归属机构编码 | VARCHAR(32) | 关系 | P03 | 有加工 | ods_cust_info_di.branch_id | 可空 | — |
| F010 | join_date | 开户日期 | DATE | 维度 | P13 | 有加工 | ods_cust_info_di.join_date | 可空 | — |
| F011 | dep_bal_cur | 存款余额-当期 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F012 | dep_bal_m1 | 存款余额-近1月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F013 | dep_bal_m3 | 存款余额-近3月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F014 | dep_bal_m12 | 存款余额-近12月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F015 | dep_cnt_cur | 存款账户数-当期 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F016 | dep_cnt_m1 | 存款账户数-近1月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F017 | dep_cnt_m3 | 存款账户数-近3月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F018 | dep_cnt_m12 | 存款账户数-近12月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F019 | dep_txn_cur | 存款交易笔数-当期 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F020 | dep_txn_m1 | 存款交易笔数-近1月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F021 | dep_txn_m3 | 存款交易笔数-近3月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F022 | dep_txn_m12 | 存款交易笔数-近12月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F023 | dep_avg_cur | 存款户均余额-当期 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F024 | dep_avg_m1 | 存款户均余额-近1月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F025 | dep_avg_m3 | 存款户均余额-近3月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F026 | dep_avg_m12 | 存款户均余额-近12月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F027 | wea_bal_cur | 理财余额-当期 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F028 | wea_bal_m1 | 理财余额-近1月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F029 | wea_bal_m3 | 理财余额-近3月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F030 | wea_bal_m12 | 理财余额-近12月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F031 | wea_cnt_cur | 理财账户数-当期 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F032 | wea_cnt_m1 | 理财账户数-近1月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F033 | wea_cnt_m3 | 理财账户数-近3月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F034 | wea_cnt_m12 | 理财账户数-近12月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F035 | wea_txn_cur | 理财交易笔数-当期 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F036 | wea_txn_m1 | 理财交易笔数-近1月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F037 | wea_txn_m3 | 理财交易笔数-近3月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F038 | wea_txn_m12 | 理财交易笔数-近12月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F039 | wea_avg_cur | 理财户均余额-当期 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F040 | wea_avg_m1 | 理财户均余额-近1月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F041 | wea_avg_m3 | 理财户均余额-近3月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F042 | wea_avg_m12 | 理财户均余额-近12月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F043 | fnd_bal_cur | 基金余额-当期 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F044 | fnd_bal_m1 | 基金余额-近1月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F045 | fnd_bal_m3 | 基金余额-近3月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F046 | fnd_bal_m12 | 基金余额-近12月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F047 | fnd_cnt_cur | 基金账户数-当期 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F048 | fnd_cnt_m1 | 基金账户数-近1月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F049 | fnd_cnt_m3 | 基金账户数-近3月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F050 | fnd_cnt_m12 | 基金账户数-近12月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F051 | fnd_txn_cur | 基金交易笔数-当期 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F052 | fnd_txn_m1 | 基金交易笔数-近1月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F053 | fnd_txn_m3 | 基金交易笔数-近3月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F054 | fnd_txn_m12 | 基金交易笔数-近12月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F055 | fnd_avg_cur | 基金户均余额-当期 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F056 | fnd_avg_m1 | 基金户均余额-近1月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F057 | fnd_avg_m3 | 基金户均余额-近3月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F058 | fnd_avg_m12 | 基金户均余额-近12月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F059 | loa_bal_cur | 贷款余额-当期 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F060 | loa_bal_m1 | 贷款余额-近1月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F061 | loa_bal_m3 | 贷款余额-近3月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F062 | loa_bal_m12 | 贷款余额-近12月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F063 | loa_cnt_cur | 贷款账户数-当期 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F064 | loa_cnt_m1 | 贷款账户数-近1月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F065 | loa_cnt_m3 | 贷款账户数-近3月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F066 | loa_cnt_m12 | 贷款账户数-近12月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F067 | loa_txn_cur | 贷款交易笔数-当期 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F068 | loa_txn_m1 | 贷款交易笔数-近1月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F069 | loa_txn_m3 | 贷款交易笔数-近3月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F070 | loa_txn_m12 | 贷款交易笔数-近12月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F071 | loa_avg_cur | 贷款户均余额-当期 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F072 | loa_avg_m1 | 贷款户均余额-近1月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F073 | loa_avg_m3 | 贷款户均余额-近3月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F074 | loa_avg_m12 | 贷款户均余额-近12月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F075 | ins_bal_cur | 保险余额-当期 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F076 | ins_bal_m1 | 保险余额-近1月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F077 | ins_bal_m3 | 保险余额-近3月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F078 | ins_bal_m12 | 保险余额-近12月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F079 | ins_cnt_cur | 保险账户数-当期 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F080 | ins_cnt_m1 | 保险账户数-近1月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F081 | ins_cnt_m3 | 保险账户数-近3月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F082 | ins_cnt_m12 | 保险账户数-近12月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F083 | ins_txn_cur | 保险交易笔数-当期 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F084 | ins_txn_m1 | 保险交易笔数-近1月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F085 | ins_txn_m3 | 保险交易笔数-近3月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F086 | ins_txn_m12 | 保险交易笔数-近12月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F087 | ins_avg_cur | 保险户均余额-当期 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F088 | ins_avg_m1 | 保险户均余额-近1月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F089 | ins_avg_m3 | 保险户均余额-近3月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F090 | ins_avg_m12 | 保险户均余额-近12月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F091 | bon_bal_cur | 债券余额-当期 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F092 | bon_bal_m1 | 债券余额-近1月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F093 | bon_bal_m3 | 债券余额-近3月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F094 | bon_bal_m12 | 债券余额-近12月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F095 | bon_cnt_cur | 债券账户数-当期 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F096 | bon_cnt_m1 | 债券账户数-近1月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F097 | bon_cnt_m3 | 债券账户数-近3月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F098 | bon_cnt_m12 | 债券账户数-近12月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F099 | bon_txn_cur | 债券交易笔数-当期 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F100 | bon_txn_m1 | 债券交易笔数-近1月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F101 | bon_txn_m3 | 债券交易笔数-近3月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F102 | bon_txn_m12 | 债券交易笔数-近12月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F103 | bon_avg_cur | 债券户均余额-当期 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F104 | bon_avg_m1 | 债券户均余额-近1月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F105 | bon_avg_m3 | 债券户均余额-近3月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F106 | bon_avg_m12 | 债券户均余额-近12月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F107 | is_hold_dep | 是否持有存款 | CHAR(1) | 标签 | P08 | 有加工 | ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F108 | is_hold_wea | 是否持有理财 | CHAR(1) | 标签 | P08 | 有加工 | ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F109 | is_hold_fnd | 是否持有基金 | CHAR(1) | 标签 | P08 | 有加工 | ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F110 | is_hold_loa | 是否持有贷款 | CHAR(1) | 标签 | P08 | 有加工 | ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F111 | is_hold_ins | 是否持有保险 | CHAR(1) | 标签 | P08 | 有加工 | ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F112 | is_hold_bon | 是否持有债券 | CHAR(1) | 标签 | P08 | 有加工 | ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | — |
| F113 | is_hold_dep_12m | 近12月是否持有存款 | CHAR(1) | 标签 | P09 | 有加工 | ods_acct_balance_di.prod_code | 可空 | — |
| F114 | is_hold_wea_12m | 近12月是否持有理财 | CHAR(1) | 标签 | P09 | 有加工 | ods_acct_balance_di.prod_code | 可空 | — |
| F115 | is_hold_fnd_12m | 近12月是否持有基金 | CHAR(1) | 标签 | P09 | 有加工 | ods_acct_balance_di.prod_code | 可空 | — |
| F116 | is_hold_loa_12m | 近12月是否持有贷款 | CHAR(1) | 标签 | P09 | 有加工 | ods_acct_balance_di.prod_code | 可空 | — |
| F117 | is_hold_ins_12m | 近12月是否持有保险 | CHAR(1) | 标签 | P09 | 有加工 | ods_acct_balance_di.prod_code | 可空 | — |
| F118 | is_hold_bon_12m | 近12月是否持有债券 | CHAR(1) | 标签 | P09 | 有加工 | ods_acct_balance_di.prod_code | 可空 | — |
| F119 | cust_lvl | 客户等级 | VARCHAR(2) | 维度 | P11 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle | 可空 | — |
| F120 | is_risk_cust | 是否风险客户 | CHAR(1) | 标签 | P12 | 有加工 | ods_acct_balance_di.risk_flag | 可空 | — |
| F121 | first_txn_date | 首次交易日期 | DATE | 维度 | P13 | 有加工 | ods_acct_balance_di.first_txn_date | 可空 | — |
| F122 | last_txn_date | 最近交易日期 | DATE | 维度 | P13 | 有加工 | ods_acct_balance_di.last_txn_date | 可空 | — |
| F123 | bal_rank_in_region | 区域内余额排名 | INTEGER | 度量 | P14 | 有加工 | ods_cust_info_di.region_id, ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle | 可空 | — |
| F124 | contact_phone | 联系电话 | VARCHAR(128) | 属性 | P15 | 有加工 | ods_acct_balance_di.mobile, ods_acct_balance_di.home_phone | 可空 | — |
| F125 | acct_cnt | 账户总数 | BIGINT | 度量 | P16 | 有加工 | ods_acct_balance_di.acct_id | 可空 | — |
| F126 | tot_bal | 总余额 | DECIMAL(20,2) | 度量 | P17 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle | 可空 | — |
| F127 | overdue_loa_bal | 逾期30天以上贷款余额 | DECIMAL(20,2) | 度量 | P18 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.prod_code, ods_acct_balance_di.overdue_days | 可空 | — |
| F128 | data_date | 数据日期 | DATE | 维度 | P01 | 常量/变量 | 常量/变量 | 非空 | — |
| F129 | etl_cycle | 加工批次 | VARCHAR(16) | 审计 | P19 | 常量/变量 | 常量/变量 | 可空 | — |
| F130 | etl_time | 加工时间 | TIMESTAMP | 审计 | P19 | 常量/变量 | 常量/变量 | 可空 | — |
| F131 | data_src | 数据来源系统 | VARCHAR(32) | 审计 | P19 | 常量/变量 | 常量/变量 | 可空 | — |
| F132 | del_flag | 删除标志 | CHAR(1) | 审计 | P19 | 常量/变量 | 常量/变量 | 可空 | — |

## 度量口径
### 度量
| 度量 | 定义 | 算法模板 | 过滤 | 时间窗 | 能否加总 | 单位 | 确认程度 |
|---|---|---|---|---|---|---|---|
| 各产品余额 | 按产品 × 统计口径汇总的账户余额；以当期存款为例：dep_bal_cur | SUM(CASE WHEN t.stat_cycle = 'CUR' AND t.prod_code = 'DEP' THEN t.balance ELSE 0 END) | 只统计当期、近1月、近3月、近12月四个统计口径；上游只取 del_flag = '0' 的有效账户 | 当期 / 近1月 / 近3月 / 近12月（随列变化） | 同一客户各时间口径之间不可加；可按客户加总 | 元 | 从草稿事实得出 |
| 各产品账户数 | 按产品 × 统计口径的去重账户数；以当期存款为例：dep_cnt_cur | COUNT(DISTINCT CASE WHEN t.stat_cycle = 'CUR' AND t.prod_code = 'DEP' THEN t.acct_id END) | 只统计当期、近1月、近3月、近12月四个统计口径；上游只取 del_flag = '0' 的有效账户 | 当期 / 近1月 / 近3月 / 近12月（随列变化） | 同一客户各时间口径之间不可加；可按客户加总 | 个 | 从草稿事实得出 |
| 各产品交易笔数 | 按产品 × 统计口径的账户记录数；以当期存款为例：dep_txn_cur | COUNT(CASE WHEN t.stat_cycle = 'CUR' AND t.prod_code = 'DEP' THEN t.acct_id END) | 只统计当期、近1月、近3月、近12月四个统计口径；上游只取 del_flag = '0' 的有效账户 | 当期 / 近1月 / 近3月 / 近12月（随列变化） | 同一客户各时间口径之间不可加；可按客户加总 | 笔 | 从草稿事实得出 |
| 各产品户均余额 | 按产品 × 统计口径的户均余额；以当期存款为例：dep_avg_cur | AVG(CASE WHEN t.stat_cycle = 'CUR' AND t.prod_code = 'DEP' THEN t.balance END) | 只统计当期、近1月、近3月、近12月四个统计口径；上游只取 del_flag = '0' 的有效账户 | 当期 / 近1月 / 近3月 / 近12月（随列变化） | 户均不能加总 | 元 | 从草稿事实得出 |
| 总余额 | 当期全部产品的余额之和（含存款、理财、基金、贷款、保险、债券） | SUM(CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END) | 只统计当期（stat_cycle = 'CUR'）的账户余额 | 当期 | 跨数据日期不可加（每日都是全量快照）；可按客户加总 | 元 | 从草稿事实得出 |

### 枚举
| 枚举 | 列 | 取值 | 确认程度 |
|---|---|---|---|
| 客户类型名称 | cust_type_name | 个人、企业 | 从草稿事实得出 |
| 客户等级 | cust_lvl | A、B、C、D | 从草稿事实得出 |
| 是否风险客户 | is_risk_cust | Y=是、N=否 | 从草稿事实得出 |

### 分类规则
- **客户等级分档**（cust_lvl）：按当期总余额分档：≥500 万 A、≥100 万 B、>0 C、其余 D｜模板：`CASE WHEN SUM(CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END) >= 5000000 THEN 'A' WHEN SUM(CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END) >= 1000000 THEN 'B' WHEN SUM(CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END) > 0 THEN 'C' ELSE 'D' END`｜确认程度：从草稿事实得出｜依据：表达式原文

## 依据与数据检查
- 粒度键唯一性：未验证｜行数 未取到｜检查 0 笔
- 尚未记录任何数据检查：以上内容全部只有静态证据

## 矛盾提示
- 无
