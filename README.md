# Analyzer Agent

DWS 数据仓库 ETL 资产理解工具——帮你快速理解一个 ETL 资产的数据从哪来、怎么加工的、字段怎么映射的，自动生成文档。

在 dsh（DeepSeek Harness）里使用：输入 `/dws-pipeline-analyzer` 或直接用自然语言说需求，就能分析一个 ETL 资产。仓库里有三个技能：`dws-pipeline-analyzer`（过程视角：怎么加工的）、`dws-asset-ontology`（语义视角：这个资产是什么）和 `dws-object-ontology`（对象视角：一组表描述的对象是什么、怎么连）。

> 📋 **[更新日志](更新日志.md)** — 每次更新了什么，看这里

---

## 快速开始（3 步上手）

### 第 1 步：获取代码

如果你已经 clone 了代码仓，直接用最新代码就行：

```bash
git pull
```

如果是第一次使用，在代码仓页面下载 ZIP 包解压，或者 git clone 代码仓到本地。

### 第 2 步：安装

**Windows**：双击 `install.bat`

**macOS / Linux**：终端里执行 `bash install.sh`

安装脚本会自动完成：创建 Python 虚拟环境 → 安装依赖（openpyxl、sqlglot）→ 把三个技能复制到 dsh 技能目录（`~/.agents/skills/`），dsh 会自动发现。

> **前提条件**：电脑上已装 Python 3.10+（[下载地址](https://www.python.org/downloads/)）。Windows 装完 Python 后需要重新打开命令行窗口。

### 第 3 步：在 dsh 里使用

1. 打开 dsh（DeepSeek Harness），选好工作区（建议选制品所在的目录，产物会生成在它下面）
2. 在对话框里输入，比如：

```
/dws-pipeline-analyzer 分析这个制品包：execution_tasks.xlsx
/dws-pipeline-analyzer 分析这个制品目录：路径/to/制品目录     # 推荐：资产全部制品放一个目录
```

把路径换成你的实际文件或目录。另外两个技能用法一样：`/dws-asset-ontology`（这个资产是什么）、`/dws-object-ontology`（一组表描述的对象是什么）。不带 `/技能名`、直接用自然语言说需求也可以，dsh 会按技能描述自动选用。

等几秒钟，就会在 `output/{资产名}/` 目录下生成三个交付文件：
- **mapping.xlsx** — 字段映射：每个字段从哪个源表哪个字段来的（实体级+属性级，DDL 有则带类型/中文名/主键分布键）
- **资产说明书.html** — 可视化报告（用浏览器打开），含数据流图、加工逻辑、质量评估、调度信息
- **技术设计.md** — 技术文档

（knowledge 过程文件在同级 `_internal/` 子目录里，一般不用管它。）

就这么简单！下面是更多能力的说明。

---

## 能力总览

> **写法说明**：下表和下文的 `/analyze`、`/export-spec` 这类斜杠命令，是原 codeagent(opencode) 的写法；opencode 已下线，这些命令不再可用。在 dsh 里统一写成 `/dws-pipeline-analyzer` + 要做的事（带上是哪个文件或目录），或直接用自然语言说需求，能力本身和产物不变。

| 能力 | 命令 | 做什么 |
|------|------|--------|
| 资产文档化 | `/analyze` | 分析一个 ETL 资产（制品目录直入推荐），一条命令生成字段映射 + 资产说明书 + 技术设计文档 |
| 批量文档化 | `/analyze-batch` | 批量分析多个资产，每个出三件套 |
| 多规则组链路分析 | `/analyze-chain` | 追溯整个代码仓的关联规则组，分析从源表到最终资产的完整加工链路 |
| 字段使用检索 | `/field-search` | 搜索字段在多个表里的使用情况，输出 Excel |
| 关联影响分析 | `/impact-analysis` | 源端变更 → 本资产受什么影响，输出影响清单 |
| 跨资产影响分析 | `/impact-analysis --cross-asset` | 按表名自动定位代码仓目录，批量分析受影响资产 |
| 需求 SPEC 导出 | `/export-spec` | 术加制品 → 需求SPEC.xlsx：数据源/表关联/需求字段自动填，业务背景人工位留给人补 |
| 资产事实包导出 | `/export-facts` | 存量资产 → asset_facts.json 纯物理事实包（给 design-dev-agent 优化场景当输入） |
| 资产说明书（语义视角） | **另一个技能** `dws-asset-ontology`：`run.py --asset-dir {资产目录}` | 回答"这个资产是什么"：读 /analyze 落下的知识草稿（没有就先调 /analyze），模型做分析、自己查数据，出 `asset_manual.md` / `.html` |
| 对象语义模型（对象视角） | **第三个技能** `dws-object-ontology`：`run.py --object-dir {对象目录}` | 回答"一组表描述的对象是什么、表和表怎么连"：对象目录是放着这几张表的资产目录的文件夹，只指定它；读各表的资产说明书（没有就先跑资产本体技能），模型做分析、自己查数据，出 `object_model.md` |

---

## 各能力详解

### 1. 资产文档化（/analyze）

分析一个 ETL 资产，**一条命令跑到底**——字段映射 + 资产说明书 + 技术设计文档一次全出。

**怎么用**：

```
/analyze @制品目录/                          # 推荐：资产全部制品放一个目录
/analyze @execution_tasks.xlsx              # 术加制品包 Excel
/analyze @代码仓规则组目录/                  # 代码仓 yml 目录
/analyze DWB_TRADE_ORDER_D                  # 只说表名，自动定位代码仓目录
```

把文件或目录拖进对话框就行，AI 会自动判断输入形态（制品目录 / Excel / 代码仓目录）。

**输入**：

| 输入 | 说明 |
|------|------|
| 制品目录（推荐） | 该资产全部制品放一个目录：术加制品包 xlsx 必需，LTS 调度 excel / DQ 质量规则 excel / DDL（`*.sql`）可选——类型自动识别，无需任何附加参数 |
| execution_tasks.xlsx | 执行平台导出的术加制品包（RULE + TargetFields + GroupVariables）；LTS/DQ/DDL 可用 `--lts/--dq/--ddl-dir` 补 |
| 代码仓 yml 目录 | 规则组目录下所有 `*.yml`（一个 yml = 一条规则）；DDL/LTS/DQ 从代码仓自动发现（legacy，代码仓结构变更后下线） |

**产出**（在 `output/{资产名}/` 目录下，交付物在根、knowledge 过程件在 `_internal/`）：

| 产物 | 给谁看 | 内容 |
|------|--------|------|
| mapping.xlsx | 业务/开发 | 模板 v2：实体级（每物理表一行，JOIN/限制条件合并呈现，驱动表标主表）+ 属性级（CTE 穿透到物理源表，四枚举判型，DDL 有则填类型/中文名/主键分布键备注）；分组列=场景/来源（多来源 UNION 资产按行路径分组：来源N+公共，组行∪公共行=该组完整设计） |
| asset_report.html | 领导/新人 | 交互式报告：概览/数据流图/调度信息/目标表结构/加工逻辑/字段映射/质量评估 |
| tech_design.md | 接手维护者 | 10 章节：概述/复杂度/分段策略/表级血缘/字段映射/处理逻辑/质量评估/依赖/配置/调度 |

mapping.xlsx 与需求SPEC（/export-spec）同一条装配链，两张表逐格一致。

**可选精修**：想要 AI 补业务理解时，读 `_internal/knowledge_summary.md` 写
`_internal/knowledge_ai.md`，重跑 view_generator 覆盖视图即可（不写也已经有完整交付物）。

**常见场景**：

| 场景 | 怎么用 |
|------|--------|
| 接手不熟悉的 ETL | `/analyze`，看 asset_report.html 的概览和加工逻辑 |
| 给业务出字段映射 | `/analyze`，mapping.xlsx 发给业务 |
| 优化前现状分析 | `/analyze`，看质量评估 section 的问题列表 |
| 理解代码仓里的表 | `/analyze 表名`，自动定位目录分析 |

### 2. 批量文档化（/analyze-batch）

批量分析多个资产，每个出三件套。

```
/analyze-batch @execution_tasks.xlsx
```

### 3. 多规则组链路分析（/analyze-chain）

一个资产通常由代码仓里多个规则组协作加工完成（上游规则组写中间表 → 下游规则组读中间表 → …… → 最终 F 规则组写最终资产）。本命令自动在整个代码仓内追溯所有关联规则组，合并为一条从源表到最终资产的完整加工链路分析。

```
/analyze-chain @最终F表规则组目录
"分析 DWB_TRADE_ORDER_F 的完整加工链路"
```

### 4. 字段使用检索（/field-search）

搜索字段在多个表里的使用情况。

```
/field-search @execution_tasks.xlsx amount,user_id
```

### 5. 关联影响分析（/impact-analysis）

源端变更 → 本资产受什么影响，输出影响清单 Excel。

```
/impact-analysis @变更清单.xlsx @资产knowledge目录    # 单资产
"源端字段变了对我的资产有什么影响"                      # 自然语言触发
```

变更清单模板在 `dws-pipeline-analyzer/templates/` 目录下。

### 6. 需求 SPEC 导出（/export-spec）

把资产制品逆向解析为 **需求SPEC.xlsx**——按需求文档模板五 sheet 重组的**面向人的交付件**，给需求/评审流程用。

```
/export-spec @execution_tasks.xlsx      # 单文件即可，同目录 LTS/DDL 自动识别
/export-spec 制品目录
```

- **自动填**：数据源清单（源表/DDL 中文说明/主键分布键/LTS 调度匹配）、表关联（ON/限制/写入前/预处理五段式）、需求字段（穿透源表字段/直取或加工判型/资产表字段中文名）
- **人工补**：Sheet1 业务背景等业务语义列——AI 不代填，留给需求流程的人
- 多场景资产（如当前/历史分区）会先列出场景让你选，SPEC 按单场景出
- 拿不到的列留空并写备注（缺 DDL/LTS 可放进制品目录补料重跑）

### 7. 资产事实包导出（/export-facts）

存量资产 → **asset_facts.json**（纯物理事实包，机器契约），给 design-dev-agent 优化场景作为存量现状输入。零 AI 介入，一条命令一次交卷。

```
/export-facts @execution_tasks.xlsx
/export-facts 制品目录
```

### 8. 资产说明书·语义视角（本体技能 `dws-asset-ontology`）

上面的 `/analyze` 回答"这个资产**怎么加工的**"；本体技能回答"这个资产**是什么**"——出一份
**资产说明书** `asset_manual.md`：一行是什么、怎么取数、每一列是什么意思（按族）、度量怎么算、
哪里有矛盾，每条信息带依据与确认程度，并用数据验证。给人看，也给别的模型看——终极用法是别的模型
拿着它把用户的问题换成 SQL 去答问。

这是**第二个技能**：仓库里的 `dws-asset-ontology/` 目录，安装时与本技能一起装。两个技能各自独立，
之间只有一个文件——`/analyze` 落在 `{资产目录}/_internal/knowledge_draft.json` 的**知识草稿**。
你只需要触发本体技能一次，它负责到底：

```
制品目录 ──(dws-pipeline-analyzer：/analyze)──────────> {资产目录}/_internal/knowledge_draft.json
         ──(dws-asset-ontology：run.py --asset-dir …)──> {资产目录}/asset_manual.md + .json + .html
```

**引擎负责追和拼，模型负责读懂和解释，工具只组卷、记账、提提醒。** 一条原则：确定性的动作、
能完全准确反映现状的，交给脚本；判断归模型。技能给模型一个基本流程（读 → 写 → 查数据），
内容上少设限：工具只守两条底线，其余只提醒、不拦出稿。

- **引擎是单一真相**：知识草稿是引擎产出的完整事实——每列的血缘、全链路标记（直取/有加工/常量）、
  表达式签名，每一步的全范围关联，DDL 声明的表结构、调度、质量规则。它只承载确定性的内容；
  需要查数据才能知道的事不在草稿里。本体技能不解析 SQL，草稿缺的事实由引擎补。
- **模型当分析师**：读概要，按来源表 / 全链路 / 用法筛着看列，自己判断怎么归族、每列是什么角色、
  一行是什么，从头写说明书的结构化内容 `manual.json`（五个要素：一行是什么、取数规则、列目录按族、
  度量口径、矛盾）。概要里"表达式模板相同的列"只是一条事实，角色、行类型只是线索。
- **数据验证必做，由模型决定查什么**：先跑工具起草的画像（第一轮行数与各列的形态、空值率，记下后出必做的一档：粒度键、
  取值、函数依赖、互斥、码值↔名称；读画像报告里的意外清单和留给你的问题，要再探的 `--stage ask` 按问题出题）；
  再把自己的疑问写成 SQL、用库访问能力（内网是 dbkit，结果选 JSON）执行、`--try` 先试算再落账，
  每次检查写一句能判真假的主张（如 `key_cnt = row_cnt`），`--stage log --claim` 记一笔，工具按结果算真假并留证。
- **只守两条底线，其余只提醒**：列要全（没归族的列是缺口）；查没查数据要如实（"已验证"要求粒度键
  恰好被一笔成立的检查验证过）。说明书随时能出，缺口和提醒写在抬头；没有待确认清单——只有矛盾才提醒。
- **说明书只说这张表自己的情况**：这张表和别的表怎么连，资产级不知道，也不记（见下一节）；工具把自己从
  知识草稿里取的加工事实（目标表、来源表、加工里的关联）补进说明书。网页视图 `asset_manual.html` 与 md、json 同源。

```
python dws-pipeline-analyzer/run.py analyze --input 制品目录 --output ./output/      # 逆向技能：落知识草稿，打印「输出目录」
python dws-asset-ontology/run.py --asset-dir output/DWB_XXX                        # 本体技能：概要 + 骨架（角色初始值、同干簇）+ 画像第一轮（并打印下一步）
python dws-asset-ontology/run.py --asset-dir output/DWB_XXX --stage log --kind 唯一性 --fields F001,F128 --claim "key_cnt = row_cnt" --purpose "…" --sql "…" --result-file r.txt
python dws-asset-ontology/run.py --asset-dir output/DWB_XXX --stage render          # 出 asset_manual.md / .json / .html（与 asset_report.html 同级）
```

三个技能都不依赖斜杠命令。三步流程、分工、一个样例写在 `dws-asset-ontology/SKILL.md`；
说明书的结构与记检查的写法用 `--stage schema` 看。

### 9. 对象语义模型·对象视角（对象本体技能 `dws-object-ontology`）

资产说明书回答"**这张表是什么**"；对象本体技能回答"**一组表描述的对象是什么、表和表怎么连**"——出一份
**对象语义模型** `object_model.md`：对象是什么、有哪些属性和组成部分、和别的对象怎么连（用哪两列、基数多少、
键可不可靠）、身上会发生什么、每张表在模型里是什么角色。以"机会点"为例：机会点信息是主数据源，方案和预测
是它的组成部分，审批单是它的来源，客户是它的关联对象——"想看某个客户提供的机会点方案"要走的路径，
提问时从这些关系里现算（本层只存关系，不存路径）。

这是**第三个技能**：仓库里的 `dws-object-ontology/` 目录。三层各读各的，上层只读下层的交付物。**对象级在资产级的
上一层**：一个文件夹 = 一个对象——放着这几张表的资产目录的那个文件夹就是**对象目录**，只需指定它，技能认出下面的
资产目录，对象语义模型出在这里、和资产目录同级：

```
机会点/                        ← 对象目录：只需指定它
├── DWB_OPP_INFO_D/            ← 资产目录（/analyze 的输出目录，asset_manual.md|json|html 都在里面）
├── DWB_OPP_PLAN_D/
├── …
├── object_model.md|json|html  ← 对象语义模型，与资产目录同级
└── _internal/object/          ← 过程件
```

**层级有先后**：资产级一次只看一张表，不知道表和表的关系（说明书里不记）；资产之间的关系在对象级才找。

- **工具只拼事实**：把各表说明书拼成跨表事实——哪些表说的是同一个主体、同名列出现在哪几张表（物理来源是否相同）、
  某张表自己的加工里把哪两列关联过。连接怎么认、关系叫什么、基数多少，由模型判断。
- **模型当分析师**：读事实，从头写 `model.json`（对象 / 属性 / 组成部分 / 关系 / 动作 / 数据映射 / 一致性问题）；
  **关系与动作用名字互相引用，不设编号；关系类型不设枚举；不存取数路径**。
- **数据验证必做**：先跑关联列画像（每张表每个关联列的行数、去重数、空值数），再给两端都有数据的每条关系
  查一笔引用完整性（`--stage log --claim "orphan_cnt = 0"`）。样例里数据就纠正了想当然：28 个机会点没有方案、
  10 个没有预测，所以"包含方案 / 包含预测"的基数是 0..N 而不是 1..N。
- **只守两条底线**：每张表都有角色（输入的每张表都要在模型里，名字引用要能落地）；查没查数据要如实。
  模型随时能出，缺口和提醒写在抬头。

```
python dws-object-ontology/run.py --object-dir output/机会点                 # 认出下面的资产目录并登记 + 准备；以后每条命令只带 --object-dir
python dws-object-ontology/run.py --object-dir output/机会点 --stage log --kind 引用完整性 --claim "orphan_cnt = 0" --sql "…" --result-file r.txt
python dws-object-ontology/run.py --object-dir output/机会点 --stage render   # 出 object_model.md / .json / .html
```

资产目录散在别处、不在同一个文件夹下时，用 `--assets {资产目录1},{资产目录2},…` 逐个指定。
样例（合成资产）：`docs/samples/object_level/` 本身就是一个对象目录——`object_model.html` 是给人看的视图
（关系图 + 六页），五张表的资产目录是它的直接子文件夹。三步流程、分工写在 `dws-object-ontology/SKILL.md`；
模型的结构用 `--stage schema` 看。

---

## 核心技术能力

### SQL 理解引擎

| 构造 | 支持情况 |
|------|---------|
| SELECT / WITH...SELECT | ✓ |
| UNION / UNION ALL / INTERSECT / EXCEPT（含CTE内部UNION） | ✓ |
| CTE（单层 / 嵌套 / 递归穿透） | ✓ |
| JOIN（LEFT/INNER/FULL/CROSS/子查询） | ✓ |
| 窗口函数 / 行转列 / LISTAGG / Oracle 方言 | ✓ |
| 注释别名（/* field_name */） | ✓ |
| I 视图封装（F→I 自动发现） | ✓ |
| 调度信息自动发现（LTS 调度任务） | ✓ |

### 自动检测

- **加工模式**：CTE 预聚合 / 行转列 / SCD2 / 增量去重等 7-8 个模式
- **加载策略**：全量 / 增量 / 分区交换，用于影响分析风险判定
- **调度信息**：自动从代码仓 LTS 目录发现 F+I 调度任务，展示调度周期/依赖/执行Job
- **质量评估**：类型一致性、JOIN 缺 ON、SELECT *、调度过度约束等检查

---

## FAQ

**Q: 没有 DDL 文件能用吗？**
能。DDL 是可选增强，没有时字段类型留空，分析照常进行。

**Q: SQL 里有 CTE，mapping 能穿透吗？**
能。属性级 mapping 穿透 CTE，直接显示物理源表原始字段。

**Q: 代码仓 yml 和术加制品包 Excel 有什么区别？**
输入格式不同但产出一致。代码仓 yml 是规则组的原始定义，术加制品包 Excel 是执行平台导出的。两种输入走同一引擎，产出完全一致。

**Q: 一个资产由多个规则组加工怎么办？**
用 `/analyze-chain`，自动在整个代码仓追溯关联规则组，合并成一条完整链路分析。

**Q: 需求SPEC（/export-spec）和字段映射（/analyze）有什么区别？**
mapping.xlsx 给开发/业务对字段用；需求SPEC.xlsx 给需求/评审流程用——按需求文档模板五 sheet 重组，技术侧内容自动填，业务背景等列留给人工补。

**Q: 批量分析时某组失败了怎么办？**
读 `batch_logs/batch_N.log` 查看错误。单组崩溃不影响其他组。

**Q: 影响分析怎么用？**
先跑 `/analyze` 生成 knowledge，再跑 `/impact-analysis` 传变更清单 + knowledge。跨资产模式在变更清单填 Sheet3 受影响表清单。

**Q: 分析一个 ETL 需要多长时间？**
通常几秒（脚本分析）。复杂资产（13规则+400字段+DDL）约 2-3 秒。

**Q: 调度信息是怎么来的？**
三种来源：制品目录里放了 LTS 调度 excel（推荐，自动识别）、代码仓 yml 场景从 LTS 目录自动发现、或用 `--lts` 显式指定。调度任务展示在资产说明书的"调度信息"区块，也会参与需求SPEC 的数据源调度匹配。单独只给一个 xlsx 文件且不带 `--lts` 时没有调度信息。

**Q: `_internal` 目录是什么？**
knowledge 过程文件（knowledge_draft.json / knowledge_summary.md / knowledge_ai.md）放在这里，是 AI 精修的材料，不是交付物。给业务/评审看 mapping.xlsx、html、tech_design.md 这三个根目录文件就够了。

**Q: 制品目录里都该放什么？**
该资产的全部制品：术加制品包（execution_tasks.xlsx，必需）+ 可选的 LTS 调度 excel、DQ 质量规则 excel、DDL 建表语句（`*.sql`）。类型自动识别（excel 按内容指纹、DDL 按后缀），多放了别的文件不阻断、会提示人工确认。
