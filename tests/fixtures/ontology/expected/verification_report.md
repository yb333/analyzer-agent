# 数据检查报告

- 画像：行数 400｜528 个列指标
- 粒度键（cust_id, data_date）：成立（C001）
- 检查 11 笔：成立 8｜不成立 2｜其余只留证或判不了

## 检查记录
| 编号 | 类型 | 字段 | 目的 | 主张 | 结论 |
|---|---|---|---|---|---|
| C001 | 唯一性 | cust_id, data_date | 每个客户每个日期一行吗（粒度） | `key_cnt = row_cnt` | 成立（key_cnt=400, row_cnt=400） |
| C002 | 唯一性 | cert_no, data_date | 同一日期下证件号唯一吗（质量规则 DQ_0002 的声明） | `key_cnt = row_cnt` | 成立（key_cnt=400, row_cnt=400） |
| C003 | 取值 | cust_lvl | 客户等级是按阈值分的，看实际取值有哪些 | `v in ('A', 'B', 'C', 'D')` | 成立（v=A, n=109 …（共 4 行）） |
| C004 | 重算 | cust_lvl | 客户等级是不是按表达式里的分档规则算出来的（按 tot_bal 重算一遍） | `diff_cnt = 0` | 不成立（diff_cnt=303） |
| C005 | 非空 | cust_name | 客户名称真的非空吗（质量规则 DQ_0003 的声明） | `null_cnt = 0` | 成立（null_cnt=0） |
| C006 | 非空 | contact_phone | 联系电话是不是每行都有（决定它算不算必有属性） | `null_cnt = 0` | 不成立（null_cnt=36） |
| C007 | 引用完整性 | region_id | 每个区域编码都能在区域维表里找到吗 | `orphan_cnt = 0` | 成立（orphan_cnt=0） |
| C008 | 取值 | cust_type_name | 客户类型名称的实际取值（核对逻辑里的 个人/企业/未知） | `v in ('个人', '企业')` | 成立（v=个人, n=201 …（共 2 行）） |
| C009 | 重算 | tot_bal | 总余额是不是当期各产品余额之和（度量的定义按存量重算一遍） | `diff_cnt = 0` | 成立（diff_cnt=0） |
| C010 | 重算 | cust_type_name | 按表达式重算客户类型名称，与存量一致吗 | `diff_cnt = 0` | 成立（diff_cnt=0） |
| C011 | 分布 | — | 各区域等级分布（看客户等级与区域是否有关，给「变化轴」的描述作材料） | `—` | 只留证，不判 |

## 基础画像里的事实
- 常量列：region_lvl, etl_cycle, etl_time, data_src, del_flag
- 二值列：cust_type, cust_type_name, is_hold_dep, is_hold_wea, is_hold_fnd, is_hold_loa, is_hold_ins, is_hold_bon, is_hold_dep_12m, is_hold_wea_12m, is_hold_fnd_12m, is_hold_loa_12m, is_hold_ins_12m, is_hold_bon_12m, is_risk_cust
