# 资产说明书（语义视角）—— 模型工作流程

> 给模型读的流程文档。平台无关：不依赖斜杠命令，所有步骤都是
> `python {skill_dir}/run.py semantic …` 加读写文件。`{skill_dir}` 是本技能目录
> （含 `run.py` 的那一层）。

## 这件事是什么

对一张资产（一个制品目录）产出一份回答"**它是什么**"的说明书初稿——不是"怎么加工的"
（那是 `/analyze` 的过程视角），而是用本体的词汇说清楚：

- 一行是什么（对象 / 事件 / 观测），关于哪个对象
- 有哪些属性（按族），各自的角色与定义
- 连着哪些对象（关系、基数）
- 枚举、约束
- 每条陈述的确认程度与证据，以及没把握的地方

分工只有一句：**工具出证据，模型出语义，人出裁决。** 静态分析看到的只是意图，数据才说事实，
所以数据验证是必经环节，不是可选项。

## 硬规则（先读）

1. **不跳过工具。** 不自己解析 SQL / DDL，不去读 `knowledge_draft.json`。你只读
   `summary.md`，需要细节用 `--stage inspect`。
2. **数据验证必须做。** 没有实际执行过剖析脚本，不得往结果文件里填任何数；没查过数据的卡
   只能停在"草稿"。不编造、不估算、不用逻辑推算代替查询结果。
3. **确认程度不能自己升。** 卡里只能写 `proposal`（你的提议）或 `static`（静态坐实）。
   `data` 必须有回填的数据证据支撑，否则校验会退回。不要写 `human`——定案由人。
4. **守恒。** 每个字段恰好归一处：骨架（粒度键 / 对象身份 / 技术列）、某个族、或例外。
   漏一个、重一个都会被退回。
5. **名实。** 枚举里写的每个取值，必须能在逻辑声明（CASE 的结果取值）或实际取值里找到。
6. **拿不准就写进待裁决。** 卡的价值在于诚实：矛盾、疑问、没验证的，逐条列出来。

## 步骤

### 0. 准备

把该资产的全部制品放进一个目录：术加制品包 `execution_tasks.xlsx`（必需），LTS 调度、
DQ 质量规则、DDL（`*.sql`，放目录顶层）可选。确认依赖可用：

```bash
python -c "import openpyxl, sqlglot; print('OK')"
```

### 1. 取证（工具做）

```bash
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/
```

一条命令出五样（在 `{output}/{规则组英文名}/_internal/semantic/` 下）：

| 文件 | 是什么 | 谁写 |
|---|---|---|
| `pack.json` | 证据包：每列六个维度的证据、骨架候选、族候选 | 工具 |
| `summary.md` | 概要：资产卡、骨架候选、族清单（一行一族）、例外清单、关联、约束 | 工具 |
| `card_template.json` | 卡模板：族 / 例外 / 粒度 / 约束都已就位，等你填业务名和定义 | 工具 |
| `profile.sql` | 通用剖析脚本：行数、每列画像、粒度检查、分类取值 | 工具 |
| `profile_results.json` | 结果模板，等你执行脚本后填 | 你 |

宽表在这里已经被压过：三位数的列会变成个位数的族加少量例外。

### 2. 读概要，按需探查

先读 `summary.md`。要看某个族的成员、某个列的全部证据、按关键字找列：

```bash
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage inspect --family G02
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage inspect --field F123
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage inspect --search hold
```

### 3. 起草卡（你做）

先看结构说明，再把 `card_template.json` 另存为 `card.json`，在它上面改：

```bash
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage schema
```

填写顺序就是"先骨架、再成族、例外单看"：

1. **骨架**：`one_sentence`（一句话：关于谁 的什么表，一行是什么）、`row_type.time_basis`、
   `objects[].name`。粒度键、行类型、约束模板里已经按证据填好，你核对后保留或改。
2. **族**：每个 `family` 条目补 `name`、`definition`，核对 `role`（标识 / 度量 / 分类 / 标志 /
   时间 / 技术 / 描述）。变化轴（`axis`）是工具给的线索（如"产品 × 时间口径"），写进定义。
3. **例外**：每个单列条目补名字与定义，判断它是什么角色。归不进族的列往往是一张表独有的口径，
   值得单独想清楚。
4. **关系**：`target_object` 写连向哪个对象，`cardinality` / `mandatory` 有把握再填，
   没把握留 `unknown`。
5. **枚举**：只写有依据的取值。
6. **待裁决**：把名实不符、粒度存疑、该有约束却没有的地方写进 `pending`。

### 4. 形式校验（工具做）

```bash
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage validate
```

逐条报带定位的错误（如 `properties[7].name：属性名不能为空`、`[守恒] F088：没有归属`）。
改到通过为止。此时状态是**草稿**——这是正常的，数据还没查。

### 5. 数据验证（必须做）

剖析脚本的 SQL 是工具写好的只读聚合，逐条执行，把结果如实转录。

**怎么执行**：用你在当前环境可用的库访问能力（内网的 MCP 式工具、只读账号的命令行等）。
本技能不连库。大表先看脚本头部，必要时加范围重新生成脚本：

```bash
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage profile --scope "data_date = '2026-12-18'"
```

**怎么转录**：打开 `profile_results.json`，每条语句把 `status` 改成 `ok`（或 `error` 并写
`error`），`columns` 填结果列名，`rows` 填原始行（每行一个列表）。不加工、不四舍五入、
不把 null 写成 0。填完写上 `executed_at`。然后回填：

```bash
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage merge
```

工具判读后生成 `verification_report.md`：粒度是否成立、哪些列恒空或常量、分类的实际取值与
逻辑声明对不对得上、有没有执行失败的语句。**读报告，按它修订卡**：

- 粒度在数据里不成立（有重复）→ 这是重要发现，写进 `pending`（`data_refuted`），并核对粒度键
- 逻辑声明的取值与实际对不上 → 写进 `pending`（`contradiction`）
- 恒空列 → 这条属性不成立，考虑移到技术列或注明
- 有数据支撑的判断可以把确认程度升到 `data`（粒度、对象身份、唯一性约束）

再做专项验证（引用完整性、被引用键是否唯一，用来定关系的基数）：

```bash
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage targeted
# 执行 targeted.sql，转录到 targeted_results.json，然后：
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage merge --results {…/targeted_results.json}
```

必验项（全字段剖析、每个身份候选的粒度检查）都有数据后，状态才会变成**已验证**。

### 6. 渲染说明书

```bash
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage validate
python {skill_dir}/run.py semantic --dir {制品目录} --output ./output/ --stage render
```

产出 `{output}/{规则组英文名}/asset_manual.md`。形式校验不过不会出说明书——先回到第 4 步。
修订过一轮后用 `--round 2` 记轮次。

### 7. 汇报

告诉用户：说明书的路径与状态（草稿 / 已验证）、一句话结论、待裁决清单里最要紧的几条、
以及哪些判断还只有静态证据。不要把草稿说成定论。

## 常见退回原因

| 报错 | 多半是因为 |
|---|---|
| `[守恒] Fxxx 没有归属` | 模板里的条目被删了，或新增列没归族 |
| `[守恒] Fxxx 重复归属 / 已在骨架里` | 粒度键、对象身份、技术列又单列成了属性 |
| `[等级不可升] … 数据坐实` | 没回填数据就写了 `data`，或数据结论并不支持 |
| `[名实] 枚举取值 … 没有依据` | 取值是自己想的，不在逻辑声明也不在实际取值里 |
| `属性名不能为空` | 族或例外的 `name` 没填 |

## 移植说明

本流程只依赖 `run.py` 和文件读写。放在不同 agent 平台上时：把本技能目录（含 `run.py`
与 `references/`）整体放到该平台的技能目录即可，例如 `.agents/skills/` 或 `.dsh/skills/`
（DeepSeek Harness；只扫一层，不要嵌套）。
