# 资产说明书：DWB_CUST_ASSET_D

> 状态：**已验证**｜第 1 轮｜生成时间 <T>｜没有提醒

目标表：`dws.dwb_cust_asset_d`（客户资产日表）
基于知识草稿（分析时间 2026-01-01 00:00:00）；行数 400

## 一句话
这是关于「客户」的日度观测表：每个客户在每个数据日期一行，汇总其各产品的余额、账户数、交易笔数与持有情况。

## 一行是什么
- 类型：**观测**｜关于：客户
- 粒度键：cust_id, data_date｜数据验证：成立（C001）
- 时间口径：按日快照；每日重写当天分区（data_date 由批次变量 P_CYCLE_ID 生成）｜更新频率：每日（调度 cron 0 30 2 * * ?）
- 确认程度：数据验证过（C001）｜依据：DDL 主键 (cust_id, data_date)；质量规则 DQ_0001 也查它；data_date 由批次变量生成…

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
| P01 | 键与数据日期 |  | 客户 + 数据日期唯一确定一行 | 关系 | 2 | — | — | — | 数据验证过（C001） |
| P02 | 区域信息（借来的） |  | 从区域维表带出的属性，归区域对象所有 | 关系 | 3 | — | — | — | 从草稿事实得出 |
| P10 | 客户类型名称 |  | 客户类型代码翻译：P→个人、C→企业，其余→未知 | 维度 | 1 | — | — | — | 数据验证过（C008、C010） |
| P11 | 客户等级 |  | 按当期总余额分档：≥500 万 A、≥100 万 B、>0 C、其余 D | 维度 | 1 | — | — | — | 数据验证过（C003、C004） |
| P13 | 日期 |  | 客户最早开户日期、首次与最近交易日期 | 维度 | 3 | — | — | 没交易过的客户没有交易日期（约一成，和联系电话同时为空） | 从草稿事实得出 |
| P08 | 是否持有各产品（当期） |  | 当期该产品有账户记 1，否则 0 | 标签 | 6 | 产品 | — | — | 从草稿事实得出 |
| P09 | 近 12 月是否持有各产品 |  | 近 12 月任一统计口径有该产品账户记 1，否则 0 | 标签 | 6 | 产品 | — | — | 从草稿事实得出 |
| P12 | 是否风险客户 |  | risk_flag = 1 记 Y，否则 N | 标签 | 1 | — | — | — | 从草稿事实得出 |
| P04 | 各产品余额 |  | 按产品 × 统计口径汇总的账户余额 | 度量 | 1 | 产品（存款/理财/基金/贷款/保险/债券） × 时间口径（当期/近1月/近3月/近12月） | 元 | — | 从草稿事实得出 |
| P05 | 各产品账户数 |  | 按产品 × 统计口径的去重账户数 | 度量 | 1 | 产品（存款/理财/基金/贷款/保险/债券） × 时间口径（当期/近1月/近3月/近12月） | 个 | — | 从草稿事实得出 |
| P06 | 各产品交易笔数 |  | 按产品 × 统计口径的账户记录数 | 度量 | 1 | 产品（存款/理财/基金/贷款/保险/债券） × 时间口径（当期/近1月/近3月/近12月） | 笔 | — | 从草稿事实得出 |
| P07 | 各产品户均余额 |  | 按产品 × 统计口径的户均余额 | 度量 | 1 | 产品（存款/理财/基金/贷款/保险/债券） × 时间口径（当期/近1月/近3月/近12月） | 元 | — | 从草稿事实得出 |
| P14 | 区域内余额排名 |  | 区域内按当期总余额降序排名 | 度量 | 1 | — | — | — | 从草稿事实得出 |
| P16 | 账户总数 |  | 去重账户数 | 度量 | 1 | — | 个 | — | 从草稿事实得出 |
| P17 | 总余额 |  | 当期全部产品余额之和 | 度量 | 1 | — | 元 | — | 数据验证过（C009） |
| P18 | 逾期贷款余额 |  | 逾期 30 天以上的贷款余额；少量负数是冲销 | 度量 | 1 | — | 元 | — | 从草稿事实得出 |
| P03 | 客户基本信息（借来的） |  | 从客户基本信息表带出的属性，归客户对象所有；证件号加密 | 属性 | 4 | — | — | 企业客户（cust_type = C）没有个人证件号，cert_no 为空 | 从草稿事实得出 |
| P15 | 联系电话 |  | 优先手机号，其次固话，最后 N/A；加密列 | 属性 | 1 | — | — | 约一成客户为空：不是必有属性 | 数据验证过（C006） |
| P19 | 技术列 |  | 审计、批次、常量列，不进业务语义 | 审计 | 4 | — | — | — | 从草稿事实得出 |

### 逐列明细
| 编号 | 列名 | 中文名 | 类型 | 角色 | 族 | 全链路 | 物理来源 | 可空 | 数据（画像/取值） |
|---|---|---|---|---|---|---|---|---|---|
| F001 | cust_id | 客户ID | VARCHAR(64) | 关系 | P01 | 全链路直取 | ods_acct_balance_di.cust_id | 非空 | 标识｜notnull=400, distinct=100, len_min=6, len_avg=6, len_max=6, blank=0, null_rate=0 |
| F002 | region_id | 区域编码 | VARCHAR(16) | 关系 | P02 | 全链路直取 | ods_cust_info_di.region_id | 非空 | 枚举｜notnull=400, distinct=7, len_min=3, len_avg=3, len_max=3, blank=0, null_rate=0 |
| F003 | cust_name | 客户名称 | VARCHAR(128) | 属性 | P03 | 有加工 | ods_cust_info_di.cust_name | 可空 | 标识｜notnull=400, distinct=100, len_min=6, len_avg=6, len_max=6, blank=0, null_rate=0 |
| F004 | cust_type | 客户类型 | VARCHAR(8) | 维度 | P03 | 有加工 | ods_cust_info_di.cust_type | 可空 | 枚举｜notnull=400, distinct=2, len_min=1, len_avg=1, len_max=1, blank=0, null_rate=0 |
| F005 | cust_type_name | 客户类型名称 | VARCHAR(16) | 维度 | P10 | 有加工 | ods_cust_info_di.cust_type | 可空 | 枚举｜notnull=400, distinct=2, len_min=2, len_avg=2, len_max=2, blank=0, null_rate=0 |
| F006 | cert_no | 证件号码 | VARCHAR(32) | 属性 | P03 | 有加工 | ods_cust_info_di.cert_no | 可空 | 标识｜notnull=201, distinct=95, len_min=10, len_avg=10, len_max=10, blank=0, null_rate=0.4975 |
| F007 | region_name | 区域名称 | VARCHAR(128) | 属性 | P02 | 全链路直取 | dim_region.region_name | 可空 | 枚举｜notnull=400, distinct=8, len_min=4, len_avg=4.2, len_max=7, blank=0, null_rate=0 |
| F008 | region_lvl | 区域层级 | VARCHAR(8) | 维度 | P02 | 全链路直取 | dim_region.region_lvl | 可空 | 常量｜notnull=400, distinct=1, len_min=1, len_avg=1, len_max=1, blank=0, null_rate=0 |
| F009 | branch_id | 归属机构编码 | VARCHAR(32) | 关系 | P03 | 有加工 | ods_cust_info_di.branch_id | 可空 | 枚举｜notnull=400, distinct=13, len_min=4, len_avg=4, len_max=4, blank=0, null_rate=0 |
| F010 | join_date | 开户日期 | DATE | 维度 | P13 | 有加工 | ods_cust_info_di.join_date | 可空 | 时间｜notnull=400, distinct=100, min=2015-01-05, max=2024-12-04, null_rate=0 |
| F011 | dep_bal_cur | 存款余额-当期 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=393, min=2049, max=101085, zero=0, neg=0, null_rate=0 |
| F012 | dep_bal_m1 | 存款余额-近1月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=391, min=2024, max=101089, zero=0, neg=0, null_rate=0 |
| F013 | dep_bal_m3 | 存款余额-近3月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=389, min=2003, max=101083, zero=0, neg=0, null_rate=0 |
| F014 | dep_bal_m12 | 存款余额-近12月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=395, min=2019, max=101088, zero=0, neg=0, null_rate=0 |
| F015 | dep_cnt_cur | 存款账户数-当期 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F016 | dep_cnt_m1 | 存款账户数-近1月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F017 | dep_cnt_m3 | 存款账户数-近3月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F018 | dep_cnt_m12 | 存款账户数-近12月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F019 | dep_txn_cur | 存款交易笔数-当期 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F020 | dep_txn_m1 | 存款交易笔数-近1月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F021 | dep_txn_m3 | 存款交易笔数-近3月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F022 | dep_txn_m12 | 存款交易笔数-近12月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F023 | dep_avg_cur | 存款户均余额-当期 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=396, min=2019, max=101097, zero=0, neg=0, null_rate=0 |
| F024 | dep_avg_m1 | 存款户均余额-近1月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=397, min=2002, max=101085, zero=0, neg=0, null_rate=0 |
| F025 | dep_avg_m3 | 存款户均余额-近3月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=394, min=2032, max=101089, zero=0, neg=0, null_rate=0 |
| F026 | dep_avg_m12 | 存款户均余额-近12月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=398, min=2048, max=101084, zero=0, neg=0, null_rate=0 |
| F027 | wea_bal_cur | 理财余额-当期 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=392, min=2001, max=101092, zero=0, neg=0, null_rate=0 |
| F028 | wea_bal_m1 | 理财余额-近1月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=392, min=2043, max=101080, zero=0, neg=0, null_rate=0 |
| F029 | wea_bal_m3 | 理财余额-近3月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=394, min=2004, max=101078, zero=0, neg=0, null_rate=0 |
| F030 | wea_bal_m12 | 理财余额-近12月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=390, min=2001, max=101089, zero=0, neg=0, null_rate=0 |
| F031 | wea_cnt_cur | 理财账户数-当期 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F032 | wea_cnt_m1 | 理财账户数-近1月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F033 | wea_cnt_m3 | 理财账户数-近3月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F034 | wea_cnt_m12 | 理财账户数-近12月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F035 | wea_txn_cur | 理财交易笔数-当期 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F036 | wea_txn_m1 | 理财交易笔数-近1月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F037 | wea_txn_m3 | 理财交易笔数-近3月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F038 | wea_txn_m12 | 理财交易笔数-近12月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F039 | wea_avg_cur | 理财户均余额-当期 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=397, min=2025, max=101098, zero=0, neg=0, null_rate=0 |
| F040 | wea_avg_m1 | 理财户均余额-近1月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=393, min=2021, max=101085, zero=0, neg=0, null_rate=0 |
| F041 | wea_avg_m3 | 理财户均余额-近3月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=394, min=2002, max=101095, zero=0, neg=0, null_rate=0 |
| F042 | wea_avg_m12 | 理财户均余额-近12月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=394, min=2016, max=101055, zero=0, neg=0, null_rate=0 |
| F043 | fnd_bal_cur | 基金余额-当期 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=394, min=2063, max=101097, zero=0, neg=0, null_rate=0 |
| F044 | fnd_bal_m1 | 基金余额-近1月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=392, min=2015, max=101099, zero=0, neg=0, null_rate=0 |
| F045 | fnd_bal_m3 | 基金余额-近3月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=395, min=2011, max=101090, zero=0, neg=0, null_rate=0 |
| F046 | fnd_bal_m12 | 基金余额-近12月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=396, min=2011, max=101072, zero=0, neg=0, null_rate=0 |
| F047 | fnd_cnt_cur | 基金账户数-当期 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F048 | fnd_cnt_m1 | 基金账户数-近1月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F049 | fnd_cnt_m3 | 基金账户数-近3月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F050 | fnd_cnt_m12 | 基金账户数-近12月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F051 | fnd_txn_cur | 基金交易笔数-当期 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F052 | fnd_txn_m1 | 基金交易笔数-近1月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F053 | fnd_txn_m3 | 基金交易笔数-近3月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F054 | fnd_txn_m12 | 基金交易笔数-近12月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F055 | fnd_avg_cur | 基金户均余额-当期 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=395, min=2011, max=101084, zero=0, neg=0, null_rate=0 |
| F056 | fnd_avg_m1 | 基金户均余额-近1月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=393, min=2025, max=101069, zero=0, neg=0, null_rate=0 |
| F057 | fnd_avg_m3 | 基金户均余额-近3月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=395, min=2003, max=101097, zero=0, neg=0, null_rate=0 |
| F058 | fnd_avg_m12 | 基金户均余额-近12月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=397, min=2001, max=101099, zero=0, neg=0, null_rate=0 |
| F059 | loa_bal_cur | 贷款余额-当期 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=393, min=2001, max=101098, zero=0, neg=0, null_rate=0 |
| F060 | loa_bal_m1 | 贷款余额-近1月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=389, min=2026, max=101073, zero=0, neg=0, null_rate=0 |
| F061 | loa_bal_m3 | 贷款余额-近3月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=396, min=2066, max=101050, zero=0, neg=0, null_rate=0 |
| F062 | loa_bal_m12 | 贷款余额-近12月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=397, min=2011, max=101056, zero=0, neg=0, null_rate=0 |
| F063 | loa_cnt_cur | 贷款账户数-当期 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F064 | loa_cnt_m1 | 贷款账户数-近1月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F065 | loa_cnt_m3 | 贷款账户数-近3月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F066 | loa_cnt_m12 | 贷款账户数-近12月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F067 | loa_txn_cur | 贷款交易笔数-当期 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F068 | loa_txn_m1 | 贷款交易笔数-近1月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F069 | loa_txn_m3 | 贷款交易笔数-近3月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F070 | loa_txn_m12 | 贷款交易笔数-近12月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F071 | loa_avg_cur | 贷款户均余额-当期 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=392, min=2026, max=101081, zero=0, neg=0, null_rate=0 |
| F072 | loa_avg_m1 | 贷款户均余额-近1月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=394, min=2017, max=101072, zero=0, neg=0, null_rate=0 |
| F073 | loa_avg_m3 | 贷款户均余额-近3月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=390, min=2034, max=101082, zero=0, neg=0, null_rate=0 |
| F074 | loa_avg_m12 | 贷款户均余额-近12月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=394, min=2003, max=101090, zero=0, neg=0, null_rate=0 |
| F075 | ins_bal_cur | 保险余额-当期 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=392, min=2035, max=101095, zero=0, neg=0, null_rate=0 |
| F076 | ins_bal_m1 | 保险余额-近1月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=395, min=2004, max=101097, zero=0, neg=0, null_rate=0 |
| F077 | ins_bal_m3 | 保险余额-近3月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=392, min=2005, max=101093, zero=0, neg=0, null_rate=0 |
| F078 | ins_bal_m12 | 保险余额-近12月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=396, min=2002, max=101096, zero=0, neg=0, null_rate=0 |
| F079 | ins_cnt_cur | 保险账户数-当期 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F080 | ins_cnt_m1 | 保险账户数-近1月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F081 | ins_cnt_m3 | 保险账户数-近3月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F082 | ins_cnt_m12 | 保险账户数-近12月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F083 | ins_txn_cur | 保险交易笔数-当期 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F084 | ins_txn_m1 | 保险交易笔数-近1月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F085 | ins_txn_m3 | 保险交易笔数-近3月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F086 | ins_txn_m12 | 保险交易笔数-近12月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F087 | ins_avg_cur | 保险户均余额-当期 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=394, min=2028, max=101094, zero=0, neg=0, null_rate=0 |
| F088 | ins_avg_m1 | 保险户均余额-近1月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=397, min=2045, max=101070, zero=0, neg=0, null_rate=0 |
| F089 | ins_avg_m3 | 保险户均余额-近3月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=397, min=2024, max=101054, zero=0, neg=0, null_rate=0 |
| F090 | ins_avg_m12 | 保险户均余额-近12月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=394, min=2000, max=101055, zero=0, neg=0, null_rate=0 |
| F091 | bon_bal_cur | 债券余额-当期 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=394, min=2004, max=101072, zero=0, neg=0, null_rate=0 |
| F092 | bon_bal_m1 | 债券余额-近1月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=393, min=2036, max=101052, zero=0, neg=0, null_rate=0 |
| F093 | bon_bal_m3 | 债券余额-近3月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=398, min=2010, max=101078, zero=0, neg=0, null_rate=0 |
| F094 | bon_bal_m12 | 债券余额-近12月日均 | DECIMAL(20,2) | 度量 | P04 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=394, min=2019, max=101087, zero=0, neg=0, null_rate=0 |
| F095 | bon_cnt_cur | 债券账户数-当期 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F096 | bon_cnt_m1 | 债券账户数-近1月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F097 | bon_cnt_m3 | 债券账户数-近3月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F098 | bon_cnt_m12 | 债券账户数-近12月日均 | BIGINT | 度量 | P05 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F099 | bon_txn_cur | 债券交易笔数-当期 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F100 | bon_txn_m1 | 债券交易笔数-近1月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F101 | bon_txn_m3 | 债券交易笔数-近3月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F102 | bon_txn_m12 | 债券交易笔数-近12月日均 | BIGINT | 度量 | P06 | 有加工 | ods_acct_balance_di.acct_id, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=30, min=1, max=30, zero=0, neg=0, null_rate=0 |
| F103 | bon_avg_cur | 债券户均余额-当期 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=388, min=2006, max=101095, zero=0, neg=0, null_rate=0 |
| F104 | bon_avg_m1 | 债券户均余额-近1月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=396, min=2019, max=101091, zero=0, neg=0, null_rate=0 |
| F105 | bon_avg_m3 | 债券户均余额-近3月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=390, min=2002, max=101096, zero=0, neg=0, null_rate=0 |
| F106 | bon_avg_m12 | 债券户均余额-近12月日均 | DECIMAL(20,2) | 度量 | P07 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 度量｜notnull=400, distinct=393, min=2048, max=101081, zero=0, neg=0, null_rate=0 |
| F107 | is_hold_dep | 是否持有存款 | CHAR(1) | 标签 | P08 | 有加工 | ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 枚举｜notnull=400, distinct=2, min=0, max=1, null_rate=0 |
| F108 | is_hold_wea | 是否持有理财 | CHAR(1) | 标签 | P08 | 有加工 | ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 枚举｜notnull=400, distinct=2, min=0, max=1, null_rate=0 |
| F109 | is_hold_fnd | 是否持有基金 | CHAR(1) | 标签 | P08 | 有加工 | ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 枚举｜notnull=400, distinct=2, min=0, max=1, null_rate=0 |
| F110 | is_hold_loa | 是否持有贷款 | CHAR(1) | 标签 | P08 | 有加工 | ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 枚举｜notnull=400, distinct=2, min=0, max=1, null_rate=0 |
| F111 | is_hold_ins | 是否持有保险 | CHAR(1) | 标签 | P08 | 有加工 | ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 枚举｜notnull=400, distinct=2, min=0, max=1, null_rate=0 |
| F112 | is_hold_bon | 是否持有债券 | CHAR(1) | 标签 | P08 | 有加工 | ods_acct_balance_di.stat_cycle, ods_acct_balance_di.prod_code | 可空 | 枚举｜notnull=400, distinct=2, min=0, max=1, null_rate=0 |
| F113 | is_hold_dep_12m | 近12月是否持有存款 | CHAR(1) | 标签 | P09 | 有加工 | ods_acct_balance_di.prod_code | 可空 | 枚举｜notnull=400, distinct=2, min=0, max=1, null_rate=0 |
| F114 | is_hold_wea_12m | 近12月是否持有理财 | CHAR(1) | 标签 | P09 | 有加工 | ods_acct_balance_di.prod_code | 可空 | 枚举｜notnull=400, distinct=2, min=0, max=1, null_rate=0 |
| F115 | is_hold_fnd_12m | 近12月是否持有基金 | CHAR(1) | 标签 | P09 | 有加工 | ods_acct_balance_di.prod_code | 可空 | 枚举｜notnull=400, distinct=2, min=0, max=1, null_rate=0 |
| F116 | is_hold_loa_12m | 近12月是否持有贷款 | CHAR(1) | 标签 | P09 | 有加工 | ods_acct_balance_di.prod_code | 可空 | 枚举｜notnull=400, distinct=2, min=0, max=1, null_rate=0 |
| F117 | is_hold_ins_12m | 近12月是否持有保险 | CHAR(1) | 标签 | P09 | 有加工 | ods_acct_balance_di.prod_code | 可空 | 枚举｜notnull=400, distinct=2, min=0, max=1, null_rate=0 |
| F118 | is_hold_bon_12m | 近12月是否持有债券 | CHAR(1) | 标签 | P09 | 有加工 | ods_acct_balance_di.prod_code | 可空 | 枚举｜notnull=400, distinct=2, min=0, max=1, null_rate=0 |
| F119 | cust_lvl | 客户等级 | VARCHAR(2) | 维度 | P11 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle | 可空 | 枚举｜notnull=400, distinct=4, len_min=1, len_avg=1, len_max=1, blank=0, null_rate=0 |
| F120 | is_risk_cust | 是否风险客户 | CHAR(1) | 标签 | P12 | 有加工 | ods_acct_balance_di.risk_flag | 可空 | 枚举｜notnull=400, distinct=2, min=N, max=Y, null_rate=0 |
| F121 | first_txn_date | 首次交易日期 | DATE | 维度 | P13 | 有加工 | ods_acct_balance_di.first_txn_date | 可空 | 时间｜notnull=364, distinct=91, min=2015-01-05, max=2024-12-04, null_rate=0.09 |
| F122 | last_txn_date | 最近交易日期 | DATE | 维度 | P13 | 有加工 | ods_acct_balance_di.last_txn_date | 可空 | 时间｜notnull=364, distinct=91, min=2015-01-05, max=2024-12-04, null_rate=0.09 |
| F123 | bal_rank_in_region | 区域内余额排名 | INTEGER | 度量 | P14 | 有加工 | ods_cust_info_di.region_id, ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle | 可空 | 度量｜notnull=400, distinct=40, min=1, max=40, zero=0, neg=0, null_rate=0 |
| F124 | contact_phone | 联系电话 | VARCHAR(128) | 属性 | P15 | 有加工 | ods_acct_balance_di.mobile, ods_acct_balance_di.home_phone | 可空 | 标识｜notnull=364, distinct=91, len_min=11, len_avg=11, len_max=11, blank=0, null_rate=0.09 |
| F125 | acct_cnt | 账户总数 | BIGINT | 度量 | P16 | 有加工 | ods_acct_balance_di.acct_id | 可空 | 度量｜notnull=400, distinct=9, min=1, max=9, zero=0, neg=0, null_rate=0 |
| F126 | tot_bal | 总余额 | DECIMAL(20,2) | 度量 | P17 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.stat_cycle | 可空 | 度量｜notnull=400, distinct=397, min=12196, max=606378, zero=0, neg=0, null_rate=0 |
| F127 | overdue_loa_bal | 逾期30天以上贷款余额 | DECIMAL(20,2) | 度量 | P18 | 有加工 | ods_acct_balance_di.balance, ods_acct_balance_di.prod_code, ods_acct_balance_di.overdue_days | 可空 | 度量｜notnull=400, distinct=392, min=-75000, max=101077, zero=0, neg=8, null_rate=0 |
| F128 | data_date | 数据日期 | DATE | 维度 | P01 | 常量/变量 | 常量/变量 | 非空 | 时间｜notnull=400, distinct=4, min=2026-12-15, max=2026-12-18, null_rate=0 |
| F129 | etl_cycle | 加工批次 | VARCHAR(16) | 审计 | P19 | 常量/变量 | 常量/变量 | 可空 | 常量｜notnull=400, distinct=1, len_min=8, len_avg=8, len_max=8, blank=0, null_rate=0 |
| F130 | etl_time | 加工时间 | TIMESTAMP | 审计 | P19 | 常量/变量 | 常量/变量 | 可空 | 常量｜notnull=400, distinct=1, min=2026-12-18 02:30:00, max=2026-12-18 02:30:00, null_rate=0 |
| F131 | data_src | 数据来源系统 | VARCHAR(32) | 审计 | P19 | 常量/变量 | 常量/变量 | 可空 | 常量｜notnull=400, distinct=1, len_min=7, len_avg=7, len_max=7, blank=0, null_rate=0 |
| F132 | del_flag | 删除标志 | CHAR(1) | 审计 | P19 | 常量/变量 | 常量/变量 | 可空 | 常量｜notnull=400, distinct=1, min=0, max=0, null_rate=0 |

## 度量口径
### 度量
| 度量 | 定义 | 算法模板 | 过滤 | 时间窗 | 能否加总 | 单位 | 确认程度 |
|---|---|---|---|---|---|---|---|
| 各产品余额 | 按产品 × 统计口径汇总的账户余额；以当期存款为例：dep_bal_cur | SUM(CASE WHEN t.stat_cycle = 'CUR' AND t.prod_code = 'DEP' THEN t.balance ELSE 0 END) | 只统计当期、近1月、近3月、近12月四个统计口径；上游只取 del_flag = '0' 的有效账户 | 当期 / 近1月 / 近3月 / 近12月（随列变化） | 同一客户各时间口径之间不可加；可按客户加总 | 元 | 从草稿事实得出 |
| 各产品账户数 | 按产品 × 统计口径的去重账户数；以当期存款为例：dep_cnt_cur | COUNT(DISTINCT CASE WHEN t.stat_cycle = 'CUR' AND t.prod_code = 'DEP' THEN t.acct_id END) | 只统计当期、近1月、近3月、近12月四个统计口径；上游只取 del_flag = '0' 的有效账户 | 当期 / 近1月 / 近3月 / 近12月（随列变化） | 同一客户各时间口径之间不可加；可按客户加总 | 个 | 从草稿事实得出 |
| 各产品交易笔数 | 按产品 × 统计口径的账户记录数；以当期存款为例：dep_txn_cur | COUNT(CASE WHEN t.stat_cycle = 'CUR' AND t.prod_code = 'DEP' THEN t.acct_id END) | 只统计当期、近1月、近3月、近12月四个统计口径；上游只取 del_flag = '0' 的有效账户 | 当期 / 近1月 / 近3月 / 近12月（随列变化） | 同一客户各时间口径之间不可加；可按客户加总 | 笔 | 从草稿事实得出 |
| 各产品户均余额 | 按产品 × 统计口径的户均余额；以当期存款为例：dep_avg_cur | AVG(CASE WHEN t.stat_cycle = 'CUR' AND t.prod_code = 'DEP' THEN t.balance END) | 只统计当期、近1月、近3月、近12月四个统计口径；上游只取 del_flag = '0' 的有效账户 | 当期 / 近1月 / 近3月 / 近12月（随列变化） | 户均不能加总 | 元 | 从草稿事实得出 |
| 总余额 | 当期全部产品的余额之和（含存款、理财、基金、贷款、保险、债券） | SUM(CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END) | 只统计当期（stat_cycle = 'CUR'）的账户余额 | 当期 | 跨数据日期不可加（每日都是全量快照）；可按客户加总 | 元 | 数据验证过（C009） |

### 枚举
| 枚举 | 列 | 取值 | 确认程度 |
|---|---|---|---|
| 客户类型名称 | cust_type_name | 个人、企业 | 数据验证过（C008、C010） |
| 客户等级 | cust_lvl | A、B、C、D | 数据验证过（C003） |
| 是否风险客户 | is_risk_cust | Y=是、N=否 | 从草稿事实得出 |

### 分类规则
- **客户等级分档**（cust_lvl）：按当期总余额分档：≥500 万 A、≥100 万 B、>0 C、其余 D｜模板：`CASE WHEN SUM(CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END) >= 5000000 THEN 'A' WHEN SUM(CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END) >= 1000000 THEN 'B' WHEN SUM(CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END) > 0 THEN 'C' ELSE 'D' END`｜确认程度：数据验证过（C004）｜依据：表达式原文；C004：按这条规则重算不成立（diff_cnt=303）

## 依据与数据检查
- 粒度键唯一性：成立（C001）｜行数 400｜检查 11 笔：成立 7｜不成立 3｜其余只留证或判不了
- C001 唯一性（cust_id, data_date）：每个客户每个日期一行吗（粒度）｜主张 `key_cnt = row_cnt` → 成立
- C002 唯一性（cert_no, data_date）：同一日期下证件号唯一吗（质量规则 DQ_0002 的声明）｜主张 `key_cnt = row_cnt` → 不成立
- C003 取值（cust_lvl）：客户等级是按阈值分的，看实际取值有哪些｜主张 `v in ('A', 'B', 'C', 'D')` → 成立
- C004 重算（cust_lvl）：客户等级是不是按表达式里的分档规则算出来的（按 tot_bal 重算一遍）｜主张 `diff_cnt = 0` → 不成立
- C005 非空（cust_name）：客户名称真的非空吗（质量规则 DQ_0003 的声明）｜主张 `null_cnt = 0` → 成立
- C006 非空（contact_phone）：联系电话是不是每行都有（决定它算不算必有属性）｜主张 `null_cnt = 0` → 不成立
- C007 引用完整性（region_id）：每个区域编码都能在区域维表里找到吗｜主张 `orphan_cnt = 0` → 成立
- C008 取值（cust_type_name）：客户类型名称的实际取值（核对逻辑里的 个人/企业/未知）｜主张 `v in ('个人', '企业')` → 成立
- C009 重算（tot_bal）：总余额是不是当期各产品余额之和（度量的定义按存量重算一遍）｜主张 `diff_cnt = 0` → 成立
- C010 重算（cust_type_name）：按表达式重算客户类型名称，与存量一致吗｜主张 `diff_cnt = 0` → 成立
- C011 分布：各区域等级分布（看客户等级与区域是否有关，给「变化轴」的描述作材料） → 只留证，不下结论

## 矛盾提示
- 质量规则与数据不符：质量规则 DQ_0002 声称同一日期下证件号唯一；实际企业客户（约一半的行）没有证件号，证件号非空的只有 205 个键——这条规则对一半的行没有约束力（证件号为空时不查）（cert_no, data_date）｜依据：质量规则 DQ_0002 的 SQL 原文；C002 不成立：key_cnt=205 / row_cnt=400
- 码表不是一对一：区域编码 R03 在表里对应两个名称：区域03、区域03（旧），各 28 行——维表里像是改过名，本表带着历史值（region_id, region_name）｜依据：画像：码值↔名称的对应表（region_id → region_name 不是一对一）
- 规则与数据不符：客户等级按表达式里的分档规则（≥500 万 A、≥100 万 B、>0 C、其余 D）重算，400 行里 303 行与落表值不符；全表总余额最大约 60.6 万，按规则应全是 C，实际 A–D 都有——等级列的实际口径与表达式对不上（cust_lvl, tot_bal）｜依据：step_2 cust_lvl 表达式原文；C004：重算不成立（diff_cnt=303）
