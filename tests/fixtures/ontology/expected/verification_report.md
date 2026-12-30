# 数据检查报告

- 画像：行数 400｜列指标 854｜全景（必做）20 条：已记 20｜跳过 0｜待跑 0｜完成度 100%（跑完了）｜第二档 2 条｜标准检查 1 条)
- 粒度键（cust_id, data_date）：成立（C001）
- 检查 11 笔：成立 7｜不成立 3｜其余只留证或判不了

## 检查记录
| 编号 | 类型 | 字段 | 目的 | 主张 | 结论 |
|---|---|---|---|---|---|
| C001 | 唯一性 | cust_id, data_date | 每个客户每个日期一行吗（粒度） | 恒等式 `key_cnt = row_cnt` | 成立（key_cnt=400, row_cnt=400） |
| C002 | 唯一性 | cert_no, data_date | 同一日期下证件号唯一吗（质量规则 DQ_0002 的声明） | 恒等式 `key_cnt = row_cnt` | 不成立（key_cnt=205, row_cnt=400） |
| C003 | 取值 | cust_lvl | 客户等级是按阈值分的，看实际取值有哪些 | 恒等式 `v in ('A', 'B', 'C', 'D')` | 成立（参与判断 4 行） |
| C004 | 重算 | cust_lvl | 客户等级是不是按表达式里的分档规则算出来的（按 tot_bal 重算一遍） | 恒等式 `diff_cnt = 0` | 不成立（diff_cnt=303） |
| C005 | 非空 | cust_name | 客户名称真的非空吗（质量规则 DQ_0003 的声明） | 恒等式 `null_cnt = 0` | 成立（null_cnt=0） |
| C006 | 非空 | contact_phone | 联系电话是不是每行都有（决定它算不算必有属性） | 恒等式 `null_cnt = 0` | 不成立（null_cnt=36） |
| C007 | 引用完整性 | region_id | 每个区域编码都能在区域维表里找到吗 | 恒等式 `orphan_cnt = 0` | 成立（orphan_cnt=0） |
| C008 | 取值 | cust_type_name | 客户类型名称的实际取值（核对逻辑里的 个人/企业/未知） | 恒等式 `v in ('个人', '企业')` | 成立（参与判断 2 行） |
| C009 | 重算 | tot_bal | 总余额是不是当期各产品余额之和（度量的定义按存量重算一遍） | 恒等式 `diff_cnt = 0` | 成立（diff_cnt=0） |
| C010 | 重算 | cust_type_name | 按表达式重算客户类型名称，与存量一致吗 | 恒等式 `diff_cnt = 0` | 成立（diff_cnt=0） |
| C011 | 分布 | — | 各区域等级分布（看客户等级与区域是否有关，给「变化轴」的描述作材料） | 只留证 `—` | 只留证，不判 |

## 不成立的检查要有下文
**恒等式**不成立（唯一、一致、重算）是真发现：数据就是这样 → 改说明书或写进 conflicts，在依据里引用它的编号；SQL 写错了 → 重查后交代一句。**阈值**不成立是和预期差得远：改阈值重记（先 `--try` 试算），或照原样落账并在说明书里解释。没有下文的，`--stage check` 报缺口。

- C002（恒等式，cert_no, data_date）：`key_cnt = row_cnt`；数据实际：key_cnt=205, row_cnt=400
- C004（恒等式，cust_lvl）：`diff_cnt = 0`；数据实际：diff_cnt=303
- C006（恒等式，contact_phone）：`null_cnt = 0`；数据实际：null_cnt=36

## 基础画像里的事实
- 常量列：region_lvl, etl_cycle, etl_time, data_src, del_flag
- 二值列：cust_type, cust_type_name, is_hold_dep, is_hold_wea, is_hold_fnd, is_hold_loa, is_hold_ins, is_hold_bon, is_hold_dep_12m, is_hold_wea_12m, is_hold_fnd_12m, is_hold_loa_12m, is_hold_ins_12m, is_hold_bon_12m, is_risk_cust
- 形态：度量 100 · 枚举 19 · 常量 5 · 标识 4 · 时间 4

## 画像的账（每条语句的状态）

| 编号 | 优先级 | 做什么 | 状态 | 备注 |
|---|---|---|---|---|
| S001 | P0 行数与粒度键 | 范围内的总行数 | 已记 |  |
| S002 | P0 行数与粒度键 | 第一轮·列画像：cust_id … dep_txn_m1 | 已记 |  |
| S003 | P0 行数与粒度键 | 第一轮·列画像：dep_txn_m3 … wea_avg_m1 | 已记 |  |
| S004 | P0 行数与粒度键 | 第一轮·列画像：wea_avg_m3 … loa_bal_m1 | 已记 |  |
| S005 | P0 行数与粒度键 | 第一轮·列画像：loa_bal_m3 … ins_cnt_m1 | 已记 |  |
| S006 | P0 行数与粒度键 | 第一轮·列画像：ins_cnt_m3 … bon_txn_m1 | 已记 |  |
| S007 | P0 行数与粒度键 | 第一轮·列画像：bon_txn_m3 … is_risk_cust | 已记 |  |
| S008 | P0 行数与粒度键 | 第一轮·列画像：first_txn_date … del_flag | 已记 |  |
| S009 | P0 行数与粒度键 | 粒度键分析：候选粒度键（cust_id, data_date）在范围内唯一吗 | 已记 |  |
| S010 | P0 行数与粒度键 | 粒度键分析：去掉粒度键里的任一列，还唯一吗（还唯一说明那一列是多余的） | 已记 |  |
| S011 | P0 行数与粒度键 | 粒度键分析：每个 data_date 分区里候选粒度键唯一吗 | 已记 |  |
| S012 | P1 每列的取值 | 取值频次：region_id, cust_type, cust_type_name, region_name, branch_id…（每个值多少行） | 已记 |  |
| S013 | P1 每列的取值 | 取值频次：is_hold_wea_12m, is_hold_fnd_12m, is_hold_loa_12m, is_hold_ins_12m, is_hold_bon_12m…（每个值多少行） | 已记 |  |
| S020 | P1 每列的取值 | 码值与名称的对应：cust_type→cust_type_name、region_id→region_name | 已记 |  |
| S014 | P2 列间关系 | 函数依赖：cust_type 解释了哪些列（每个取值下各列有几个不同值） | 已记 |  |
| S015 | P2 列间关系 | 函数依赖：cust_lvl 解释了哪些列（每个取值下各列有几个不同值） | 已记 |  |
| S016 | P2 列间关系 | 函数依赖：region_id 解释了哪些列（每个取值下各列有几个不同值） | 已记 |  |
| S017 | P2 列间关系 | 函数依赖：branch_id 解释了哪些列（每个取值下各列有几个不同值） | 已记 |  |
| S018 | P2 列间关系 | 函数依赖：cust_id 解释了哪些列（每个取值下各列有几个不同值） | 已记 |  |
| S019 | P2 列间关系 | 互斥与同进同出：cert_no×first_txn_date；cert_no×last_txn_date；cert_no×contact_phone；first_txn_date×last_txn_date；first_txn_date×contact_phone；last_txn_date×contact_phone | 已记 |  |
| S021 | 标准检查 | 粒度键（cust_id, data_date）唯一吗——工具按说明书声明起草 | 已记 |  |
| S022 | 第二档 | 条件非空：cert_no 的空值跟着谁走——按 region_id, cust_type, branch_id, is_hold_dep… 看 | 已记 |  |
| S023 | 第二档 | 条件非空：cert_no 的空值跟着谁走——按 is_hold_bon_12m, cust_lvl, is_risk_cust… 看 | 已记 |  |
