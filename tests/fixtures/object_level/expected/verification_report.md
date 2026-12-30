# 数据检查报告：网

- 检查 10 笔：成立 6｜不成立 3｜其余只留证或判不了

## 指向检查

| 语句 | 对象 | 表 | 列 | 行数 | 非空值 | 去重 | 能在主表找到 | 匹配率 | 结论 |
|---|---|---|---|---|---|---|---|---|---|
| S001 | 机会点 | DWB_OPP_PLAN_D | opp_id | 180 | 180 | 92 | 180 | 100.0% | 全部匹配 |
| S001 | 机会点 | DWB_OPP_FCST_M | opp_id | 663 | 663 | 113 | 660 | 99.6% | 阈值内 |
| S001 | 机会点 | DWB_OPP_APPROVAL_D | opp_id | 100 | 55 | 55 | 55 | 100.0% | 全部匹配 |
| S002 | 客户 | DWB_OPP_INFO_D | cust_id | 120 | 120 | 53 | 120 | 100.0% | 全部匹配 |
| S002 | 客户 | DWB_OPP_PLAN_D | cust_id | 180 | 180 | 48 | 180 | 100.0% | 全部匹配 |
| S002 | 客户 | DWB_OPP_APPROVAL_D | cust_id | 100 | 100 | 50 | 100 | 100.0% | 全部匹配 |
| S003 | 审批单 | DWB_OPP_INFO_D | apply_no | 120 | 58 | 55 | 58 | 100.0% | 全部匹配 |

## 检查记录
| 编号 | 类型 | 涉及的表 | 目的 | 主张 | 结论 |
|---|---|---|---|---|---|
| O001 | 指向检查 | DWB_OPP_INFO_D、DWB_OPP_PLAN_D、DWB_OPP_FCST_M、DWB_OPP_APPROVAL_D | 指向「机会点」的列都能在主表 DWB_OPP_INFO_D 里找到吗（每组指向一行） | 阈值 `all(match_rate >= 0.99)` | 成立（参与判断 3 行） |
| O002 | 指向检查 | DIM_CUSTOMER、DWB_OPP_INFO_D、DWB_OPP_PLAN_D、DWB_OPP_APPROVAL_D | 指向「客户」的列都能在主表 DIM_CUSTOMER 里找到吗（每组指向一行） | 恒等式 `all(matched_cnt = notnull_cnt)` | 成立（参与判断 3 行） |
| O003 | 指向检查 | DWB_OPP_APPROVAL_D、DWB_OPP_INFO_D | 指向「审批单」的列都能在主表 DWB_OPP_APPROVAL_D 里找到吗（每组指向一行） | 恒等式 `all(matched_cnt = notnull_cnt)` | 成立（src=DWB_OPP_INFO_D, col=apply_no, row_cnt=120, notnull_cnt=58, distinct_cnt=55, matched_cnt=58, match_rate=1） |
| O004 | 引用完整性 | DWB_OPP_FCST_M、DWB_OPP_INFO_D | 预测能关联到机会点的比例：孤立记录占比（想表达「基本能关联、有少数例外」就写带范围的主张） | 阈值 `orphan_rate < 0.01` | 成立（orphan_rate=0.0045） |
| O005 | 引用完整性 | DWB_OPP_INFO_D、DWB_OPP_APPROVAL_D | 机会点.来源审批单号 → 审批单.审批单号：孤立记录数（不含空值），并统计来源审批单号为空的机会点 | 恒等式 `orphan_cnt = 0` | 成立（orphan_cnt=0, blank_cnt=62） |
| O006 | 基数 | DWB_OPP_INFO_D、DWB_OPP_APPROVAL_D | 转化为多个机会点的审批单数量 | 阈值 `multi_cnt > 0` | 成立（multi_cnt=3） |
| O007 | 冗余一致性 | DWB_OPP_PLAN_D、DWB_OPP_INFO_D | 方案.客户号 与 机会点当前客户号 的不一致行数 | 恒等式 `diff_cnt = 0` | 不成立（diff_cnt=16, row_cnt=180, transferred_cnt=5） |
| O008 | 基数 | DWB_OPP_INFO_D、DWB_OPP_PLAN_D、DWB_OPP_FCST_M | 每个机会点平均的方案数、预测行数 |  `` | 只留证，不判 |
| O009 | 基数 | DWB_OPP_INFO_D、DWB_OPP_PLAN_D | 每个机会点都有方案吗：没有方案的机会点数 | 恒等式 `no_plan_cnt = 0` | 不成立（no_plan_cnt=28） |
| O010 | 基数 | DWB_OPP_INFO_D、DWB_OPP_FCST_M | 每个机会点都有预测吗：没有预测的机会点数 | 恒等式 `no_fcst_cnt = 0` | 不成立（no_fcst_cnt=10） |

## 没全部匹配的指向

每个指向的结论：全部匹配 / 阈值内 / 不成立。不成立的要有下文——这组键不能用于取数就在指向上标 `reliable: false` 并写 `issue`；指向错了就改；想表达「基本能匹配、有少数例外」就 log-profile 时带阈值主张（如 `all(match_rate >= 0.99)`）。

- S001 机会点 ← DWB_OPP_FCST_M.opp_id：阈值内，非空 663、找到 660，匹配率 99.6%

## 不成立的检查要有下文
恒等式不成立（引用完整性、基数、重算）是真发现：改模型（基数、键是否可靠）或写进 issues，在依据里引用它的编号；阈值不成立是和预期差得远：改阈值重记（先 `--try` 试算），或照原样落账并在模型里解释。

- O007（恒等式）：`diff_cnt = 0`；数据实际：diff_cnt=16, row_cnt=180, transferred_cnt=5
- O009（恒等式）：`no_plan_cnt = 0`；数据实际：no_plan_cnt=28
- O010（恒等式）：`no_fcst_cnt = 0`；数据实际：no_fcst_cnt=10
