# 数据检查报告：机会点

- 检查 11 笔：成立 6｜不成立 4｜其余只留证或判不了

## 关联列画像
| 表 | 列 | 行数 | 去重数 | 空值数 |
|---|---|---|---|---|
| DIM_CUSTOMER | cust_id | 60 | 60 | 0 |
| DIM_CUSTOMER | cust_name | 60 | 60 | 0 |
| DIM_CUSTOMER | manager_id | 60 | 8 | 0 |
| DWB_OPP_APPROVAL_D | apply_no | 100 | 100 | 0 |
| DWB_OPP_APPROVAL_D | cust_id | 100 | 50 | 0 |
| DWB_OPP_APPROVAL_D | prod_code | 100 | 5 | 0 |
| DWB_OPP_APPROVAL_D | opp_id | 100 | 55 | 45 |
| DWB_OPP_APPROVAL_D | data_date | 100 | 1 | 0 |
| DWB_OPP_FCST_M | opp_id | 663 | 113 | 0 |
| DWB_OPP_FCST_M | fcst_month | 663 | 6 | 0 |
| DWB_OPP_FCST_M | data_date | 663 | 1 | 0 |
| DWB_OPP_INFO_D | opp_id | 120 | 120 | 0 |
| DWB_OPP_INFO_D | opp_name | 120 | 120 | 0 |
| DWB_OPP_INFO_D | cust_id | 120 | 53 | 0 |
| DWB_OPP_INFO_D | cust_name | 120 | 53 | 0 |
| DWB_OPP_INFO_D | prod_code | 120 | 5 | 0 |
| DWB_OPP_INFO_D | manager_id | 120 | 8 | 0 |
| DWB_OPP_INFO_D | apply_no | 120 | 55 | 62 |
| DWB_OPP_INFO_D | data_date | 120 | 1 | 0 |
| DWB_OPP_PLAN_D | plan_id | 180 | 180 | 0 |
| DWB_OPP_PLAN_D | opp_id | 180 | 92 | 0 |
| DWB_OPP_PLAN_D | opp_name | 180 | 92 | 0 |
| DWB_OPP_PLAN_D | cust_id | 180 | 48 | 0 |
| DWB_OPP_PLAN_D | data_date | 180 | 1 | 0 |

## 检查记录
| 编号 | 类型 | 涉及的表 | 目的 | 主张 | 结论 |
|---|---|---|---|---|---|
| O001 | 引用完整性 | DWB_OPP_INFO_D、DIM_CUSTOMER | 机会点.客户号 → 客户.客户号：孤立记录数 | 恒等式 `orphan_cnt = 0` | 成立（orphan_cnt=0） |
| O002 | 引用完整性 | DWB_OPP_PLAN_D、DWB_OPP_INFO_D | 方案.机会点编号 → 机会点.机会点编号：孤立记录数 | 恒等式 `orphan_cnt = 0` | 成立（orphan_cnt=0） |
| O003 | 引用完整性 | DWB_OPP_FCST_M、DWB_OPP_INFO_D | 预测.机会点编号 → 机会点.机会点编号：孤立记录数 | 恒等式 `orphan_cnt = 0` | 不成立（orphan_cnt=3） |
| O004 | 引用完整性 | DWB_OPP_FCST_M、DWB_OPP_INFO_D | 预测能关联到机会点的比例：孤立记录占比（想表达「基本能关联、有少数例外」就写带范围的主张） | 阈值 `orphan_rate < 0.01` | 成立（orphan_rate=0.0045） |
| O005 | 引用完整性 | DWB_OPP_APPROVAL_D、DWB_OPP_INFO_D | 审批单.回写的机会点编号 → 机会点.机会点编号：孤立记录数（不含空值） | 恒等式 `orphan_cnt = 0` | 成立（orphan_cnt=0） |
| O006 | 引用完整性 | DWB_OPP_INFO_D、DWB_OPP_APPROVAL_D | 机会点.来源审批单号 → 审批单.审批单号：孤立记录数（不含空值），并统计来源审批单号为空的机会点 | 恒等式 `orphan_cnt = 0` | 成立（orphan_cnt=0, blank_cnt=62） |
| O007 | 基数 | DWB_OPP_INFO_D、DWB_OPP_APPROVAL_D | 转化为多个机会点的审批单数量 | 阈值 `multi_cnt > 0` | 成立（multi_cnt=3） |
| O008 | 冗余一致性 | DWB_OPP_PLAN_D、DWB_OPP_INFO_D | 方案.客户号 与 机会点当前客户号 的不一致行数 | 恒等式 `diff_cnt = 0` | 不成立（diff_cnt=16, row_cnt=180, transferred_cnt=5） |
| O009 | 基数 | DWB_OPP_INFO_D、DWB_OPP_PLAN_D、DWB_OPP_FCST_M | 每个机会点平均的方案数、预测行数 |  `` | 只留证，不判 |
| O010 | 基数 | DWB_OPP_INFO_D、DWB_OPP_PLAN_D | 每个机会点都有方案吗：没有方案的机会点数 | 恒等式 `no_plan_cnt = 0` | 不成立（no_plan_cnt=28） |
| O011 | 基数 | DWB_OPP_INFO_D、DWB_OPP_FCST_M | 每个机会点都有预测吗：没有预测的机会点数 | 恒等式 `no_fcst_cnt = 0` | 不成立（no_fcst_cnt=10） |

## 不成立的检查要有下文
恒等式不成立（引用完整性、基数、重算）是真发现：改模型（基数、键是否可靠）或写进 issues，在依据里引用它的编号；阈值不成立是和预期差得远：改阈值重记（先 `--try` 试算），或照原样落账并在模型里解释。

- O003（恒等式）：`orphan_cnt = 0`；数据实际：orphan_cnt=3
- O008（恒等式）：`diff_cnt = 0`；数据实际：diff_cnt=16, row_cnt=180, transferred_cnt=5
- O010（恒等式）：`no_plan_cnt = 0`；数据实际：no_plan_cnt=28
- O011（恒等式）：`no_fcst_cnt = 0`；数据实际：no_fcst_cnt=10
