# 数据检查报告

- 已记录检查 10 笔｜行数：400
- 必验门：行数 有｜所声明粒度键的唯一性 成立 → **已验证**

## 检查记录
| 编号 | 检查 | 字段 | 目的 | 结论 |
|---|---|---|---|---|
| C001 | 行数 | — | 范围内的总行数（基础画像脚本 S001） | 行数 400 |
| C002 | 基础画像 | — | 全列基础画像（基础画像脚本 S002 起，共 7 条） | 记了 528 个列指标 |
| C003 | 唯一性 | cust_id, data_date | 每个客户每个日期一行吗（粒度） | 成立（400 个不同键 = 行数 400） |
| C004 | 唯一性 | cert_no, data_date | 同一日期下证件号唯一吗（质量规则 DQ_0002 的声明） | 成立（400 个不同键 = 行数 400） |
| C005 | 实际取值 | cust_type_name | 客户类型名称的实际取值（核对逻辑里的 个人/企业/未知） | 实际取值：企业、个人 |
| C006 | 实际取值 | cust_lvl | 客户等级是按阈值分的，看实际取值有哪些 | 实际取值：A、D、C、B |
| C007 | 非空 | cust_name | 客户名称真的非空吗（质量规则 DQ_0003 的声明） | 成立 |
| C008 | 非空 | contact_phone | 联系电话是不是每行都有（决定它算不算必有属性） | 不成立（null_cnt=36） |
| C009 | 引用完整性 | region_id | 每个区域编码都能在区域维表里找到吗 | 成立 |
| C010 | 留证 | — | 留证：各区域等级分布（给待裁决里「等级是否与区域相关」作材料） | 不判（留证） |

## 基础画像里的事实
- 常量列：region_lvl, etl_cycle, etl_time, data_src, del_flag
- 二值列：cust_type, cust_type_name, is_hold_dep, is_hold_wea, is_hold_fnd, is_hold_loa, is_hold_ins, is_hold_bon, is_hold_dep_12m, is_hold_wea_12m, is_hold_fnd_12m, is_hold_loa_12m, is_hold_ins_12m, is_hold_bon_12m, is_risk_cust
