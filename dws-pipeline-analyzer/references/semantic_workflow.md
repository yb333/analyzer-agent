# 资产说明书（语义视角）—— 模型工作流程

> 给模型读的流程文档。你是分析师：看证据、下判断、有疑问就查数据、写卡。
> 平台无关：不依赖斜杠命令，所有步骤都是 `python {skill_dir}/run.py semantic …` 加读写文件。
> `{skill_dir}` 是本技能目录（含 `run.py` 的那一层）。

## 分工

一条原则：**确定性的动作、能完全准确反映现状的，交给脚本；判断归模型。**

| 谁 | 做什么 |
|---|---|
| 工具 | 解析制品，给出每一列的事实：来源、表达式、类型、约束、怎么被使用 |
| 工具 | 起草一份可选的基础画像 SQL（行数、各列非空数/去重数/最小最大，纯统计） |
| 你 | 判断：怎么归族、每列是什么角色、一行是什么、关于哪个对象、连着谁 |
| 你 | 决定查什么数据，自己写 SQL，经库访问能力执行，看结果，修正判断 |
| 工具 | 你每做一次检查，它从原始数字判断主张成不成立，并留证 |
| 工具 | 守形式：字段不漏不重、引用真实、没数据支撑不能写"数据坐实" |

工具给的族、角色、行类型都只是**线索**，可能不准。你可以用，也可以不用。

## 这份产物是什么

对一张资产（一个制品目录）回答"**它是什么**"——不是"怎么加工的"（那是 `/analyze` 的过程视角），
而是用本体的词汇说清楚：一行是什么（对象 / 事件 / 观测），关于哪个对象，有哪些属性，连着哪些对象，
枚举与约束，每条陈述的确认程度与证据，以及没把握的地方。

## 硬规则

1. **不跳过工具去看原文。** 不自己解析 SQL / DDL，不读 `knowledge_draft.json`。事实从 `summary.md`
   和 `--stage fields` / `--stage inspect` 来。
2. **数据验证必须做，由你决定查什么。** 没查过数据的卡只能停在"草稿"。不编造结果，不估算。
3. **确认程度不能自己升。** 卡里只能写 `proposal` 或 `static`。`data` 必须有一条工具判过、
   结论成立的检查记录支撑。不要写 `human`——定案由人。
4. **每列恰好归一处。** 粒度键 / 对象身份 / 技术列（这三者算一个桶）、某个族、或例外。
5. **枚举取值要有依据。** 每个取值必须能在逻辑声明（CASE 的结果取值）或检查记录的实际取值里找到。
6. **拿不准就写进待裁决。** 卡的价值在于诚实。

## 步骤

### 0. 准备

把该资产的全部制品放进一个目录：术加制品包 `execution_tasks.xlsx`（必需），LTS 调度、DQ 质量规则、
DDL（`*.sql`，放目录顶层）可选。

### 1. 取证（工具做）

```bash
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/
```

产物在 `{output}/{规则组英文名}/_internal/semantic/` 下：

| 文件 | 是什么 |
|---|---|
| `summary.md` | 概要。前面全是事实：资产、列的构成、键与约束、关联与资格、取值映射。最后一节才是工具线索 |
| `profile.sql` | 可选的基础画像脚本：行数 + 各列非空数/去重数/最小最大。跑不跑你定 |
| `card_skeleton.json` | 一张空卡，只有资产名和空结构。另存为 `card.json` 再写 |
| `pack.json` | 证据包全量（工具维护，你不用直接读） |

### 2. 看证据，形成判断

先读 `summary.md`。然后按你需要的方式看列：

```bash
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage fields                 # 全量列清单
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage fields --from ods_cust --expressions
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage fields --usage join
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage fields --transform pivot --json
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage inspect --field F123
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage inspect --search hold
```

`fields` 可以按来源表（`--from`）、转换类型（`--transform`）、类型族（`--type`）、用法（`--usage`）
筛选；`--json` 给原始记录（含表达式）。宽表动辄上百列，先按来源表和用法筛着看，比从头读到尾有效。

这一步你要回答的问题是：

- **一行是什么？** 看键约束（主键、唯一键、质量规则）、分组键、窗口分区列、写入方式、分区列。
  是对象的当前状态，还是按期的观测，还是一件件发生的事？
- **关于哪个对象？** 粒度键里去掉时间，剩下的就是这个对象的身份。
- **列怎么归族？** 同一个来源、同一个表达式模板、同一套命名形态的列，多半是一个族。
  每个族写一条属性，变化轴（比如"产品 × 时间口径"）写进定义。
- **每列是什么角色？** 标识、度量、分类、标志、时间、技术、描述。借来的属性
  （从别的表 JOIN 带出来的）归它原来的对象。审计、批次、常量列归技术列。
- **连着哪些对象？** 关联条件里的列指向别的对象。几对几，看两侧的键是否唯一。
- **哪些地方有名实不符、粒度存疑、该有约束却没有？** 记下来，放进待裁决。

### 3. 写第一版卡

```bash
python {skill_dir}/run.py semantic --stage schema          # 卡的结构（不用带 --dir）
```

把 `card_skeleton.json` 另存为 `card.json`，按结构说明写。族候选你核对过、觉得对的，`family` 填族编号；
想自己归组的，用 `fields` 把几列写成一条属性。然后校验：

```bash
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage validate
```

逐条报带定位的错误，改到通过。此时状态是**草稿**，正常——数据还没查。这一版卡里你已经声明了粒度键。

### 4. 查数据（你决定查什么、你写 SQL）

整理到哪一步起了疑问，就写一条查询去确认。常见的疑问：

- 粒度真是这样吗 → 这组列的去重键数是否等于行数
- 质量规则/DDL 说某列唯一、非空，数据里成立吗
- 某列是分类，实际取值有哪些，和逻辑里写的一致吗
- 某列是不是恒空或常量（那它就不是一条真实属性）
- 关联到的对象表里，每个键都找得到吗
- 按定义重算一遍，和存量值对得上吗

用你在当前环境可用的库访问能力（内网的 MCP 式工具、只读账号的命令行等）执行。本技能不连库。
大表记得限定分区。每做一次检查，记一笔。命令写成**一行**（PowerShell 不认行尾反斜杠续行）；SQL 里有引号不好转义时，把 SQL 写进文件用 `--sql-file`：

```bash
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage checks      # 记录约定
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage log --check unique --fields cust_id,data_date --purpose "每个客户每个日期一行吗" --sql "SELECT COUNT(*) AS key_cnt FROM (SELECT DISTINCT cust_id, data_date FROM dws.dwb_cust_asset_d) t" --result-file result.txt
```

工具不看你的 SQL 怎么写，只按检查类型认结果列的**别名**（唯一性认 `key_cnt`，非空认 `null_cnt`……），
从原始数字判断成不成立。结果文本是"表头一行 + 数据行"，CSV、制表符、Markdown 表格都认。

**没有可用的库访问能力时**（比如平台的 MCP 没开）：不要跳过验证，更不要编结果。把要执行的每条检查
整理成清单交给用户——检查类型、涉及字段、目的、SQL 原文、结果列的别名要求——由用户执行后把结果文本
存成文件给你；你再用 `--stage log --result-file` 记账，继续后面的步骤。在用户给回结果之前，卡停在草稿。

面对上百列，可以先把可选的基础画像跑一遍省得逐列写：

```bash
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage profile --scope "data_date = '2026-12-18'"
# 执行 profile.sql；S001 的结果记成 --check row_count，其余几条的结果放一个文件（空行隔开）记成 --check profile
```

每次 `log` 之后工具会重判全部记录并更新 `verification_report.md`。**读报告，按它修订卡**：

- 粒度在数据里不成立 → 重要发现：改粒度键，或写进待裁决（`data_refuted`）
- 逻辑声明的取值与实际对不上 → 待裁决（`contradiction`）
- 恒空列 → 这条属性不成立，移到技术列或注明
- 有检查支撑的判断可以升到 `data`（粒度、对象身份、唯一性、非空、引用完整性）

### 5. 定稿与渲染

```bash
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage validate
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage render
```

状态变成**已验证**的条件：有行数记录，且卡上声明的粒度键做过唯一性检查并成立。
形式校验不过不会出说明书。修订过一轮用 `--round 2` 记轮次。

### 6. 汇报

告诉用户：说明书的路径与状态（草稿 / 已验证）、一句话结论、你做了哪些数据检查、结论是什么、
待裁决里最要紧的几条。不要把草稿说成定论。

## 常见退回原因

| 报错 | 多半是因为 |
|---|---|
| `[守恒] Fxxx 没有归属` | 这一列既不在粒度键/身份/技术列里，也没归进任何属性 |
| `[守恒] Fxxx 重复归属 / 已在骨架里` | 同一列写了两处，或把粒度键又单列成了属性 |
| `[等级不可升] … 没有检查记录` | 写了 `data`，但没有那次检查，或检查的字段组和这处不一致 |
| `[等级不可升] … 被数据否证` | 查过了，数据说不成立——改判断，别硬写 |
| `[名实] 枚举取值 … 没有依据` | 取值是自己想的，不在逻辑声明也不在检查记录里 |
| `属性名不能为空` | 族或例外的 `name` 没填 |

## 移植说明

本流程只依赖 `run.py` 和文件读写。放在不同 agent 平台上时：把本技能目录（含 `run.py` 与
`references/`）整体放到该平台的技能目录即可，例如 `.agents/skills/` 或 `.dsh/skills/`
（DeepSeek Harness；只扫一层，不要嵌套）。
