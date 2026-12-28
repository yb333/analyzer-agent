---
name: dws-pipeline-analyzer
description: |-
  DWS ETL 制品包分析器：从制品包（execution_tasks.xlsx）或代码仓 yml 反向提取 ETL 知识。
  过程视角"这个资产怎么加工的"：analyze → mapping.xlsx、asset_report.html、tech_design.md。
  "这个资产是什么"不归本技能：交给 dws-asset-ontology 技能（它直接读本技能 /analyze 落下的知识草稿）。
  "一组表描述的对象是什么、怎么连"（对象语义模型）也不归本技能：交给 dws-object-ontology 技能。
  触发——用户给了制品包/xlsx/yml，或说：分析这个表、ETL是干什么的、字段血缘、数据从哪来、生成mapping、
  出报告、文档化、资产盘点、现状分析；源端变更、字段变了、影响分析（→影响分析）。
  "资产说明书"默认指过程视角的 asset_report.html。分不清先问用户。
---

# DWS ETL 制品包分析器

## 先选入口（AI agent 必读）

同一份制品能回答两个不同的问题，产物都叫"资产说明书"，但不是一份东西。用户没说清要哪种时先问，别猜。

| 用户要的是 | 入口 | 产出 |
|------|------|------|
| 这个资产**怎么加工的**（加工逻辑、字段血缘、mapping、技术设计文档） | `run.py analyze`，流程见下方"工作流程" | `mapping.xlsx`、`asset_report.html`、`tech_design.md` |
| 这个资产**是什么**（一行是什么、关于哪个对象、有哪些属性） | **不在本技能**：交给 `dws-asset-ontology` 技能——它读本技能 /analyze 落在 `{输出目录}/_internal/knowledge_draft.json` 的知识草稿，没有就先调本技能的 /analyze | 说明书 `asset_manual.md`，由那个技能产在同一个输出目录 |
| 一组表描述的**对象**是什么、表和表**怎么连**（对象语义模型） | **不在本技能**：交给 `dws-object-ontology` 技能——它读各表由 `dws-asset-ontology` 出的资产说明书；哪张表还没有，先跑那个技能 | 模型 `object_model.md`，产在你指定的对象目录 |

其余入口：`facts` / `spec`（面向 agent 的事实包、需求 SPEC）、`analyze-chain`（资产集合目录建全图）、
`batch`（多制品包批量）、`impact_analyzer`（影响分析，要先有 analyze 的产物）、`inspect`（只读探查
knowledge 草稿）、`field_search`（多规则组按关键字搜字段使用情况，出 Excel）。
参数用 `python {skill_dir}/run.py <入口> -h` 查。

用户通常怎么说——过程视角："分析这个制品包""这个表是干什么的""生成mapping""出个技术设计文档"；
影响分析："源端字段变了，对我的资产有什么影响"；
"这张表到底是什么（给本体/语义用）""出资产说明书"：交给 `dws-asset-ontology`（它会先调本技能的 /analyze，再读知识草稿）；
"这几张表描述的对象是什么、表和表怎么连"：交给 `dws-object-ontology`（它读各表的资产说明书，没有的先由资产本体技能出）。

## 依赖检查（首次执行前）

脚本依赖 `openpyxl` 和 `sqlglot`。run.py 启动时会自检依赖，缺失时友好提示安装（不会抛 ImportError 堆栈）。

AI 执行脚本前，可先检测依赖是否可用：
```bash
python -c "import openpyxl, sqlglot; print('OK')"
```
如果报 ImportError，运行 `pip install openpyxl sqlglot` 后重试。

> **安装方式说明**：
> - 用 `install.sh` / `install.bat` 安装：会创建 venv 并装依赖（偏好隔离环境）
> - 手工复制 skill 目录：只要系统 python 装好依赖即可，run.py 会自检提示
> - 本文档统一用 `python`。Windows 直接用 `python`（如果 PATH 里有 `py` launcher 也可用 `py -3`）；macOS/Linux 如果只有 `python3`，请用 `python3` 替代。注意：Windows 上不要用 `py3`（不存在这个命令）。

> **调用标识（AI agent 必读）**：你是 AI agent 时，调用本 skill 的**任何命令**都
> 统一加环境变量前缀 `ANALYZER_CALLER=agent`（运营统计 agent 采纳率；人工调用
> 不带，自动按人工计）：
> ```bash
> ANALYZER_CALLER=agent python {skill_dir}/run.py analyze --input {制品目录} --output ./output/
> ```
> PowerShell（Windows、dsh 的默认 shell）不认上面的前缀写法（会报语法错），要这样：
> ```powershell
> $env:ANALYZER_CALLER='agent'; python {skill_dir}/run.py analyze --input {制品目录} --output ./output/
> ```

---

## 工作流程

> **路径约定**：`--output` 固定用 `./output/`（基础目录）。脚本会自动在其下按
> **规则组英文名称**（取自 Excel/yml「规则组英文名称」，缺失则回退规则组编码）建子目录。
> 下文 `{output_dir}` 代指该自动创建的子目录，从 Step 1 输出日志读取真实路径。

> **输入形态自识别（2026-11-04）**：`--input` 三形态一个入口，脚本自动分流——
> - **制品目录**（推荐）：该资产全部制品放一个目录（术加制品包 xlsx 必需，
>   LTS/DQ/DDL 可选，类型自动识别）→ 一条命令全部交付物，无需任何附加参数
> - **xlsx 文件**：单独给术加制品包（无 LTS/DQ/DDL，需 `--lts/--dq/--ddl-dir` 显式补）
> - **代码仓规则组目录**（legacy）：含 `*.yml` 的目录；代码仓结构后续会变，届时下线

> **产物分层**：交付物在 `{output_dir}/` 根；knowledge 过程件在 `{output_dir}/_internal/`。

### Step 1: 执行分析脚本（一条命令跑到底）

```bash
# 制品目录直入（推荐——LTS/DQ/DDL 全自动识别）
python {skill_dir}/run.py analyze --input {制品目录} --output ./output/

# xlsx 文件（可选补 --ddl-dir/--lts/--dq）
python {skill_dir}/run.py analyze --input {input_xlsx} --output ./output/ [--ddl-dir {ddl_dir}]
```

产出（一次全出）：
- 交付物：`{output_dir}/mapping.xlsx`（模板 v2：13/15 列、分组、DDL 元数据）+
  `asset_report.html` + `tech_design.md`
- 过程件：`{output_dir}/_internal/knowledge_draft.json` + `_internal/knowledge_summary.md`

知识草稿是引擎产出的**完整事实**（每列的血缘、全链路标记、表达式签名，每步的全范围关联，DDL 声明的
表结构、调度、质量规则），也是本体技能 `dws-asset-ontology` 的唯一输入：两个技能之间只隔这一个文件。
它只承载确定性的内容——需要查数据才能知道的事不在草稿里，由下游的数据探索去做。

### Step 2（可选精修）: AI 补充业务理解后覆盖视图

**契约（渐进式披露）**：AI 从 `_internal/knowledge_summary.md` 起步——摘要已**自足**
承载本步任务的 80%（目标字段清单+DDL注释、每步字段名、WHERE/GROUP BY 原文、
加工列表达式、逻辑块的 ON 条件与带出字段）。需要更多细节时用 `run.py inspect`
定向下钻；**不要自己写 python/jq 读 `_internal/knowledge_draft.json`**
（Windows PowerShell 编码/引号不稳，且容易读错结构）：

```bash
python {skill_dir}/run.py inspect --draft {output_dir}/_internal/knowledge_draft.json --step step_1 --part sql
# --part: sql|blocks|fields|where|joins|ctes|summary（默认 summary）
# 其他选择器: --field 字段名（血缘+表达式+物理源）/ --table 表名（使用位置）/
#            --search 关键字（SQL/表达式/条件全文搜索）/ --schema（draft 结构字典）
# 纯 stdlib 只读、无副作用；--json 可叠加拿原始切片
```

AI 基于摘要（+按需 inspect），按模板格式输出自然语言，保存为 `_internal/knowledge_ai.md`：

```markdown
# 整体描述
（2-3句话描述这个ETL是干什么的）

## step_1
（这步的业务目的和加工逻辑）

## step_2
...

## 关键字段
- 字段名: 业务含义
```

然后重跑 view_generator 覆盖视图（AI 内容注入 html/tech_design）：

```bash
python {skill_dir}/run.py view_generator \
    --input {output_dir}/_internal/knowledge_draft.json \
    --ai-input {output_dir}/_internal/knowledge_ai.md \
    --output {output_dir} \
    --views all
```

### Step 3: 报告结果

```
分析完成！

目标表：{target_table}
步骤数：{steps} | 字段数：{fields} | 源表数：{sources}
加工模式：{patterns}

已生成：
- mapping.xlsx       — 字段映射（模板 v2）
- asset_report.html  — 资产说明书
- tech_design.md     — 技术设计文档

路径：{output_dir}/
```

## 三视图说明

| 视图 | 文件 | 给谁看 |
|------|------|--------|
| 字段映射 | mapping.xlsx | 业务/开发（实体级+属性级，CTE 穿透到物理源表） |
| 资产说明书 | asset_report.html | 领导/新人（7 section 交互式 HTML） |
| 技术设计文档 | tech_design.md | 接手维护（9 章节 Markdown） |

## 核心能力

- **CTE 穿透传播**：主查询引用 CTE 字段时，自动穿透加工逻辑（transform_type 升级）
- **UNION ALL 支持**：集合操作多分支全部解析（含 CTE 内部 UNION、FROM 子查询内部 UNION）
- **加工模式检测**：自动标注 CTE 预聚合/行转列/SCD2/增量去重等 7-8 个模式
- **DDL 元数据**：字段类型+中文名从 DDL COMMENT 提取（含类型归一化，保留长度/精度）
- **双源交叉验证**：TargetFields vs SQL AST 不一致预警
- **I 视图封装**：资产是对外 I 视图时，自动发现 F→I 封装链路，字段穿透 F 表；制品目录里放了 `_i` 视图的 DDL（`CREATE VIEW … AS SELECT …`）时，视图上的逻辑（关联维表扩属性、合并两张 `_f`）同样解析为最后一步，资产目录按视图名命名时产出落回该目录（facts / spec 导出不受影响，仍只导出制品包里的规则）
- **加载策略检测**：自动检测全量/增量/分区交换，用于影响分析风险判定
- **关联影响分析**：源端变更 → 本资产受什么影响，输出影响清单 Excel（16种变化类型，类型兼容性判定）

## 面向 agent 的入口（facts）

dws-reverser 等 agent 调用用 facts 入口（目录直入、一次调用一次交卷、退出码
0=交卷 / 1=制品问题 / 2=参数错误），调用合同与提示词模板见 docs/14-消费方对接指南.md：

```bash
python {skill_dir}/run.py facts --dir {制品目录} --output {ts_draft.json 绝对路径}
```

## 命令参数

### analyzer（别名 analyze）

| 参数 | 必填 | 说明 |
|------|------|------|
| `--input` | 是 | 三形态自识别：制品目录（推荐，LTS/DQ/DDL 全自动）/ execution_tasks.xlsx / 代码仓规则组目录（legacy）（agent 编排调用请用 `run.py facts`） |
| `--output` | 是 | 输出基础目录（其下按规则组英文名建子目录；交付物在根，knowledge 过程件在 `_internal/`） |
| `--dialect` | 否 | oracle/dws/auto，默认自动检测 |
| `--ddl-dir` | 否 | DDL 目录（补充字段类型和注释） |
| `--lts` | 否 | LTS 调度任务 excel（平台导出三 sheet：tasks/jobs/taskParams）；xlsx/yml 场景均可，优先于代码仓自动发现 |
| `--dq` | 否 | DQ 质量规则 excel（平台导出，主 sheet「规则基本信息」）；xlsx/yml 场景均可，优先于代码仓自动发现 |
| `--export`
| `--platform-generation` | 否 | 平台代次（baseline_v1 用），默认 1.0 |

### view_generator

| 参数 | 必填 | 说明 |
|------|------|------|
| `--input` | 是 | knowledge_draft.json 路径 |
| `--output` | 是 | 输出目录 |
| `--ai-input` | 否 | knowledge_ai.md 路径（AI 增强结果，可选） |
| `--views` | 否 | mapping/asset/techspec，默认 all |

### inspect（别名 draft_inspect）

只读探查入口（AI 定向下钻 knowledge_draft.json，纯 stdlib 无需分析依赖，
无副作用，markdown 到 stdout / `--json` 原始切片，退出码 0=查到 / 1=未查到）：

| 参数 | 必填 | 说明 |
|------|------|------|
| `--draft` | 是 | knowledge_draft.json 路径 |
| `--step` | 否 | 步骤 step_id 或 rule_code，配 `--part`（summary/sql/blocks/fields/where/joins/ctes） |
| `--field` | 否 | 字段名：血缘链+表达式+物理源 |
| `--table` | 否 | 表名：哪些步骤/逻辑块/CTE/字段用到它 |
| `--search` | 否 | 关键字：SQL/表达式/条件/DQ 全文搜索（带上下文片段） |
| `--schema` | 否 | 打印 draft 结构字典（键名不用猜，测试双锁防腐烂） |
| `--json` | 否 | 叠加任意选择器，输出原始 JSON 切片 |

## 禁止事项

- 修改 L1-L3 的任何事实数据（脚本产出）
- 跳过脚本直接用 AI 分析 SQL
- AI 增强时自己写 python/jq 读 knowledge_draft.json（用 `run.py inspect`）
- 不在本技能里替本体技能干活：要"这个资产是什么"的说明书，交给 `dws-asset-ontology`（它直接读 /analyze 落下的知识草稿）
