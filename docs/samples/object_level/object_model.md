# 对象语义模型：机会点

> 状态：**已验证**｜第 1 轮｜生成时间 2026-12-28 10:00｜没有提醒

输入的表：DIM_CUSTOMER、DWB_OPP_APPROVAL_D、DWB_OPP_FCST_M、DWB_OPP_INFO_D、DWB_OPP_PLAN_D｜主数据源：DWB_OPP_INFO_D

## 定义
一个可能成交的销售机会：归属于一个客户、针对一个产品、具有金额与所处阶段；由审批单转化或直接创建，并关联方案与预测。

- 标识：`opp_id`（机会点编号）｜粒度：每个机会点一行｜时间口径：日快照（data_date）：每日保留全部机会点的当前状态
- 数量：120｜主数据源：DWB_OPP_INFO_D（说明书：verified）
- 确认程度：从资产说明书里的事实得出｜依据：DWB_OPP_INFO_D 的资产说明书：主体为「机会点」，粒度键 opp_id + data_date（已验证）；审批通过后转化为机会点（审批表回写 opp_id，机会点记录 apply_no）；方案、预测均以 opp_id 与机会点关联…

### 在各张表里的标识
| 表 | 列 | 一个对象一行 | 说明 |
|---|---|---|---|
| DWB_OPP_INFO_D | `opp_id` | 是 | 对象的主数据源：一行对应一个机会点 |
| DWB_OPP_PLAN_D | `opp_id` | 否 | 外键：每个方案引用所属机会点 |
| DWB_OPP_FCST_M | `opp_id` | 否 | 外键：每个机会点按月一行 |
| DWB_OPP_APPROVAL_D | `opp_id` | 是 | 审批通过后回写；仅记录首个，未通过的为空 |

### 状态：阶段
- 取值列：DWB_OPP_INFO_D.`stage_name`（代码列 `stage_code`）
- 流转：初步接触 → 需求确认 → 方案报价 → 商务谈判｜取值：初步接触、需求确认、方案报价、商务谈判
- 说明：单向顺序推进（代码 10 → 40）｜确认程度：从资产说明书里的事实得出｜依据：DWB_OPP_INFO_D 的说明书：枚举「阶段名称」

### 状态：结果
- 取值列：DWB_OPP_INFO_D.`status_name`
- 流转：进行中 → 已赢 ｜ 已输｜取值：进行中、已赢、已输
- 说明：终态二选一｜确认程度：从资产说明书里的事实得出｜依据：DWB_OPP_INFO_D 的说明书：枚举「状态」

### 分类
| 分类 | 依据列 | 取值与数量 |
|---|---|---|
| 创建方式 | DWB_OPP_INFO_D.`apply_no` | 审批转化 58、直接创建 62 |

## 属性
### 基本信息
| 属性 | 取自 | 口径 | 别处的副本 |
|---|---|---|---|
| 机会点名称 | DWB_OPP_INFO_D.`opp_name` |  | DWB_OPP_PLAN_D：与主数据源血缘同源 |
| 产品代码 | DWB_OPP_INFO_D.`prod_code` |  | 无 |
| 预计成交日期 | DWB_OPP_INFO_D.`expect_date` |  | 无 |

### 金额
| 属性 | 取自 | 口径 | 别处的副本 |
|---|---|---|---|
| 机会点金额 | DWB_OPP_INFO_D.`opp_amt` | 可跨机会点求和；同一机会点跨数据日期不可累加（各日期均为全量快照） | 无 |

### 阶段与结果
| 属性 | 取自 | 口径 | 别处的副本 |
|---|---|---|---|
| 阶段 | DWB_OPP_INFO_D.`stage_name` |  | 无 |
| 结果 | DWB_OPP_INFO_D.`status_name` |  | 无 |

## 组成部分
### 方案（明细｜1:N）
- 数据源：DWB_OPP_PLAN_D｜粒度：每个方案一行｜每个对象：平均 1.96 个
- 部分自己的键：`plan_id`｜挂在对象上用的键：`opp_id`
- 确认程度：从资产说明书里的事实得出｜依据：DWB_OPP_PLAN_D 的说明书：主体「机会点方案」，粒度键 plan_id + data_date

| 属性 | 取自 | 口径 | 别处的副本 |
|---|---|---|---|
| 方案名称 | DWB_OPP_PLAN_D.`plan_name` |  | 无 |
| 方案版本 | DWB_OPP_PLAN_D.`plan_ver` |  | 无 |
| 生效日期 | DWB_OPP_PLAN_D.`eff_date` |  | 无 |
| 方案金额 | DWB_OPP_PLAN_D.`plan_amt` | 可跨方案求和；同一方案跨数据日期不可累加 | 无 |
| 方案状态 | DWB_OPP_PLAN_D.`plan_status_name` | 取值：草稿、已提交、已确认 | 无 |

- 表里另带的副本：DWB_OPP_PLAN_D 的 `opp_name, cust_id`：方案表另含机会点名称与客户号两份冗余列；其中客户号为失效副本，见关系「属于客户」

### 预测（度量｜1:N）
- 数据源：DWB_OPP_FCST_M｜粒度：每个机会点每月一行｜每个对象：每个机会点 6 行
- 部分自己的键：`opp_id, fcst_month`｜挂在对象上用的键：`opp_id`
- 确认程度：从资产说明书里的事实得出｜依据：DWB_OPP_FCST_M 的说明书：主体「机会点预测」，粒度键 opp_id + fcst_month + data_date

| 属性 | 取自 | 口径 | 别处的副本 |
|---|---|---|---|
| 预测金额 | DWB_OPP_FCST_M.`fcst_amt` | 可跨机会点、跨月份求和；同一机会点同一月份跨数据日期不可累加 | 无 |
| 预测数量 | DWB_OPP_FCST_M.`fcst_qty` | 可跨机会点、跨月份求和 | 无 |
| 预测版本 | DWB_OPP_FCST_M.`fcst_version` |  | 无 |
| 预测日期 | DWB_OPP_FCST_M.`fcst_date` |  | 无 |


## 关系
### 组合｜包含方案
机会点 **1** ── **0..N** 方案

| 关联键 | 状态 | 说明 |
|---|---|---|
| DWB_OPP_INFO_D.`opp_id` → DWB_OPP_PLAN_D.`opp_id` | 有效 |  |

- 验证：**验证通过（含告警）**（O002、O009、O010）
- 依据：DWB_OPP_PLAN_D 的加工逻辑：[main] INNER JOIN：ods.ods_opp_plan.opp_id = ods.ods_opp_info.opp_id；O002 每个方案都能关联到机会点（orphan_cnt=0），成立；O009 平均每个机会点 1.96 个方案；O010 每个机会点都有方案：不成立，28 个机会点没有方案
- 并非每个机会点都有方案：28 个没有

### 组合｜包含预测
机会点 **0..1** ── **0..N** 预测

| 关联键 | 状态 | 说明 |
|---|---|---|
| DWB_OPP_INFO_D.`opp_id` → DWB_OPP_FCST_M.`opp_id` | 有效 |  |

- 验证：**验证通过（含告警）**（O004、O003、O009、O011）
- 依据：两列物理来源不同（DWB_OPP_FCST_M.opp_id ← ods.ods_opp_fcst.opp_id；DWB_OPP_INFO_D.opp_id ← ods.ods_opp_info.opp_id）：ETL 加工中无关联，仅凭同名不足以认定；O004 孤立记录占比 0.0045，成立；O003 每条预测都能关联到机会点：不成立，3 条孤立记录；O009 有预测的机会点平均 6 行；O011 每个机会点都有预测：不成立，10 个机会点没有预测
- 预测表存在 3 行无法关联到机会点的记录（疑为已删除机会点的遗留预测）

### 来源｜来源于审批单
机会点 **0..N** ── **0..1** 审批单

| 关联键 | 状态 | 说明 |
|---|---|---|
| DWB_OPP_INFO_D.`apply_no` → DWB_OPP_APPROVAL_D.`apply_no` | 有效 |  |
| DWB_OPP_INFO_D.`opp_id` → DWB_OPP_APPROVAL_D.`opp_id` | 失效 | 回写仅记首个 |

- 验证：**验证通过（含告警）**（O005、O006、O007）
- 依据：两列物理来源不同（DWB_OPP_INFO_D.apply_no ← ods.ods_opp_info.apply_no；DWB_OPP_APPROVAL_D.apply_no ← ods.ods_opp_apply.apply_no）：审批通过后由审批表回写，机会点记录来源单号；O005 回写编号均可关联（orphan_cnt=0），成立；O006 来源单号均可关联（orphan_cnt=0），成立；apply_no 为空 62 个；O007 拆分为多个机会点的审批单 3 张
- 由动作「审批通过并转化」产生
- 审批转化 58 个，直接创建 62 个

### 关联｜属于客户
机会点 **0..N** ── **1** 客户

| 关联键 | 状态 | 说明 |
|---|---|---|
| DWB_OPP_INFO_D.`cust_id` → DIM_CUSTOMER.`cust_id` | 有效 |  |
| DWB_OPP_PLAN_D.`cust_id` → DIM_CUSTOMER.`cust_id` | 失效 | 副本已过期 |

- 验证：**验证通过（含告警）**（O001、O008）
- 依据：DWB_OPP_INFO_D 的加工逻辑：[main] INNER JOIN：ods.ods_opp_info.cust_id = ods.ods_cust_info.cust_id；两列物理来源不同（DWB_OPP_PLAN_D.cust_id ← ods.ods_opp_plan.cust_id；DWB_OPP_INFO_D.cust_id ← ods.ods_opp_info.cust_id）：方案表的客户号为创建方案时的冗余列；O001 孤立机会点 orphan_cnt=0，成立；O008 冗余列与当前值不一致 16 行，不成立
- 由动作「客户转派」改变
- 5 个机会点发生过客户转派；其在方案表中的冗余客户号仍为转派前的值

### 关联｜针对产品
机会点 **0..N** ── **1** 产品

| 关联键 | 状态 | 说明 |
|---|---|---|
| DWB_OPP_INFO_D.`prod_code` | 有效 |  |

- 验证：**未做数据验证**
- 依据：DWB_OPP_INFO_D.prod_code 全链路直取自 ods.ods_opp_info.prod_code
- 对端没有数据源：本次输入未包含产品对象的数据源，仅有产品代码

### 关联｜由客户经理负责
机会点 **0..N** ── **1** 客户经理

| 关联键 | 状态 | 说明 |
|---|---|---|
| DWB_OPP_INFO_D.`manager_id` | 有效 |  |

- 验证：**未做数据验证**
- 依据：DWB_OPP_INFO_D.manager_id 全链路直取自 ods.ods_opp_info.manager_id
- 对端没有数据源：本次输入未包含客户经理对象的数据源，仅有编号

## 动作
### 审批通过并转化（作用于 机会点）
- 效果：创建对象，并建立关系「来源于审批单」｜依据：事件记录
- 记录在：DWB_OPP_APPROVAL_D 的 `approve_status_name`、`approve_date`、`opp_id`；DWB_OPP_INFO_D 的 `apply_no`｜确认程度：数据验证过（O007）｜依据：DWB_OPP_APPROVAL_D 的说明书：族「审批结果」记了审批状态与审批日期；「回写的机会点编号」只在通过后回写；O007 拆分为多个机会点的审批单 3 张
- 一张审批单可拆分为多个机会点（3 张各 2 个）；审批表仅回写首个

### 直接创建（作用于 机会点）
- 效果：创建对象；无来源审批单｜依据：状态快照
- 记录在：DWB_OPP_INFO_D 的 `apply_no`｜确认程度：数据验证过（O006）｜依据：DWB_OPP_INFO_D 的说明书：apply_no 为空表示这个机会点不是审批转来的；O006 apply_no 为空 62 个
- 无独立记录列；以 apply_no 为空识别，共 62 个

### 阶段推进（作用于 机会点）
- 效果：变更属性「阶段」｜依据：状态快照
- 记录在：DWB_OPP_INFO_D 的 `stage_code`、`stage_name`｜确认程度：从资产说明书里的事实得出｜依据：DWB_OPP_INFO_D 的说明书：枚举「阶段名称」
- 无历史流水：无法追溯推进时间

### 赢单 / 输单（作用于 机会点）
- 效果：变更属性「结果」｜依据：状态快照
- 记录在：DWB_OPP_INFO_D 的 `status_name`｜确认程度：从资产说明书里的事实得出｜依据：DWB_OPP_INFO_D 的说明书：枚举「状态」

### 方案创建 / 提交 / 确认（作用于 方案）
- 效果：变更属性「方案状态」｜依据：状态快照
- 记录在：DWB_OPP_PLAN_D 的 `plan_status_name`｜确认程度：从资产说明书里的事实得出｜依据：DWB_OPP_PLAN_D 的说明书：枚举「方案状态」

### 预测更新（作用于 预测）
- 效果：产生新版本的预测｜依据：状态快照
- 记录在：DWB_OPP_FCST_M 的 `fcst_version`、`fcst_date`｜确认程度：从资产说明书里的事实得出｜依据：DWB_OPP_FCST_M 的说明书：族「预测版本」

### 客户转派（作用于 机会点）
- 效果：变更所属客户｜依据：数据推断
- 记录在：DWB_OPP_INFO_D 的 `cust_id`｜确认程度：数据验证过（O008）｜依据：O008 方案表冗余客户号与机会点当前客户号不一致 16 行，涉及 5 个机会点，不成立
- 无直接记录；由方案表冗余客户号与机会点当前客户号的不一致推断：5 个机会点发生转派，其 16 个方案的冗余客户号未同步

## 数据映射
| 表 | 角色 | 对象标识列 | 唯一 | 一行是什么 | 粒度键 | 时间口径 | 说明书 |
|---|---|---|---|---|---|---|---|
| DIM_CUSTOMER | 关联对象的数据源 | `` | 否 | 每个客户一行｜cust_id｜当前态 | verified |
| DWB_OPP_APPROVAL_D | 关联对象的数据源 | `opp_id` | 否 | 每张审批单一行｜apply_no, data_date｜按日快照 | verified |
| DWB_OPP_FCST_M | 组成部分的数据源 | `opp_id` | 否 | 每个机会点每月一行｜opp_id, fcst_month, data_date｜按日快照 | verified |
| DWB_OPP_INFO_D | 主数据源 | `opp_id` | 是 | 每个机会点一行｜opp_id, data_date｜按日快照 | verified |
| DWB_OPP_PLAN_D | 组成部分的数据源 | `opp_id` | 否 | 每个方案一行｜plan_id, data_date｜按日快照 | verified |

## 一致性问题
- **引用悬空**：预测表有 3 行无法关联到机会点（疑为已删除机会点的遗留预测）（影响：包含预测）｜依据：O003：orphan_cnt=3
- **冗余副本失效**：方案表的客户号为创建方案时的冗余列，16 行与机会点当前客户号不一致（涉及 5 个发生转派的机会点）（影响：属于客户、客户转派）｜依据：O008：diff_cnt=16
- **回写不完整**：审批表回写的机会点编号仅记录首个，3 张审批单各拆分为 2 个机会点（影响：来源于审批单、审批通过并转化）｜依据：O007：multi_cnt=3

## 依据与数据检查
- 对象标识：`opp_id`在主数据源的粒度键里，已随那张表的说明书验证
- 关联列画像：24 行
- 检查 11 笔：成立 6｜不成立 4｜其余只留证或判不了
- O001 引用完整性（DWB_OPP_INFO_D、DIM_CUSTOMER）：机会点.客户号 → 客户.客户号：孤立记录数｜主张 `orphan_cnt = 0` → 成立
- O002 引用完整性（DWB_OPP_PLAN_D、DWB_OPP_INFO_D）：方案.机会点编号 → 机会点.机会点编号：孤立记录数｜主张 `orphan_cnt = 0` → 成立
- O003 引用完整性（DWB_OPP_FCST_M、DWB_OPP_INFO_D）：预测.机会点编号 → 机会点.机会点编号：孤立记录数｜主张 `orphan_cnt = 0` → 不成立
- O004 引用完整性（DWB_OPP_FCST_M、DWB_OPP_INFO_D）：预测能关联到机会点的比例：孤立记录占比（想表达「基本能关联、有少数例外」就写带范围的主张）｜主张 `orphan_rate < 0.01` → 成立
- O005 引用完整性（DWB_OPP_APPROVAL_D、DWB_OPP_INFO_D）：审批单.回写的机会点编号 → 机会点.机会点编号：孤立记录数（不含空值）｜主张 `orphan_cnt = 0` → 成立
- O006 引用完整性（DWB_OPP_INFO_D、DWB_OPP_APPROVAL_D）：机会点.来源审批单号 → 审批单.审批单号：孤立记录数（不含空值），并统计来源审批单号为空的机会点｜主张 `orphan_cnt = 0` → 成立
- O007 基数（DWB_OPP_INFO_D、DWB_OPP_APPROVAL_D）：转化为多个机会点的审批单数量｜主张 `multi_cnt > 0` → 成立
- O008 冗余一致性（DWB_OPP_PLAN_D、DWB_OPP_INFO_D）：方案.客户号 与 机会点当前客户号 的不一致行数｜主张 `diff_cnt = 0` → 不成立
- O009 基数（DWB_OPP_INFO_D、DWB_OPP_PLAN_D、DWB_OPP_FCST_M）：每个机会点平均的方案数、预测行数 → 只留证，不判
- O010 基数（DWB_OPP_INFO_D、DWB_OPP_PLAN_D）：每个机会点都有方案吗：没有方案的机会点数｜主张 `no_plan_cnt = 0` → 不成立
- O011 基数（DWB_OPP_INFO_D、DWB_OPP_FCST_M）：每个机会点都有预测吗：没有预测的机会点数｜主张 `no_fcst_cnt = 0` → 不成立

## 说明
- 本层只描述关系与动作，不保存取数路径；路径在提问时基于关系即时推导。
- 关系的证据分为：ETL 加工中已关联 > 血缘同源 > 仅同名并经数据验证。
- 一条关系可包含多组关联键：有效键可用于取数，失效键标注原因。
- 多数动作仅保留当前状态、无历史流水；「客户转派」为数据推断。
- 产品、客户经理两个关联对象在本次输入中没有数据源，仅记录代码。
- 预测表与审批表之间不存在可直接关联的字段，需经机会点信息表连通。
