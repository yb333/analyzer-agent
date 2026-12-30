# Analyzer Agent

DWS 数据仓库 ETL 资产理解工具——帮你快速理解一个 ETL 资产的数据从哪来、怎么加工的、字段怎么映射的，自动生成文档。

在 dsh（DeepSeek Harness）里使用：输入 `/dws-pipeline-analyzer` 或直接用自然语言说需求，就能分析一个 ETL 资产。仓库里有三个技能：`dws-pipeline-analyzer`（过程视角：怎么加工的）、`dws-asset-ontology`（语义视角：这个资产是什么）和 `dws-object-ontology`（对象视角：这些表描述了哪些对象、怎么连——一张网）。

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

把路径换成你的实际文件或目录。另外两个技能用法一样：`/dws-asset-ontology`（这个资产是什么）、`/dws-object-ontology`（这些表是哪些对象、怎么连）。不带 `/技能名`、直接用自然语言说需求也可以，dsh 会按技能描述自动选用。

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
| 资产说明书（语义视角） | **另一个技能** `dws-asset-ontology`：`run.py --asset-dir {资产目录}` | 回答"这个资产是什么"：读 /analyze 落下的知识草稿（没有就先调 /analyze），模型做分析、自己查数据，出 `asset_manual.json` / `.html`（画像全景由脚本直接驱动 dbkit 跑，完成度并入「已验证」门槛） |
| 对象语义模型（对象视角） | **第三个技能** `dws-object-ontology`：`run.py --object-dir {网目录}` | 回答"这些表描述了哪些对象、表和表怎么连"，出一张网状的对象语义模型 `object_model.json` / `.html`：网目录是放着几张表的资产目录的文件夹，只指定它；读各表的资产说明书（没有就先跑资产本体技能），模型一块一块圈对象、认指向、自己查数据 |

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
**资产说明书** `asset_manual.json`（网页 `asset_manual.html` 从它渲染；不出 Markdown）：一行是什么、怎么取数、
每一列是什么意思（按族）、度量怎么算、哪里有矛盾，每条信息带依据与确认程度，并用数据验证。
给人看，也给别的模型看——终极用法是别的模型拿着它把用户的问题换成 SQL 去答问。

这是**第二个技能**：仓库里的 `dws-asset-ontology/` 目录，安装时与本技能一起装。两个技能各自独立，
之间只有一个文件——`/analyze` 落在 `{资产目录}/_internal/knowledge_draft.json` 的**知识草稿**。
你只需要触发本体技能一次，它负责到底：

```
制品目录 ──(dws-pipeline-analyzer：/analyze)──────────> {资产目录}/_internal/knowledge_draft.json
         ──(dws-asset-ontology：run.py --asset-dir …)──> {资产目录}/asset_manual.json + .html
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
- **数据验证必做——脚本做广度，模型做深度**：画像是工具起草的纯事实 SQL，**全景两步**都由脚本出题、自己跑：第一步
  （行数、每列形态、候选粒度键）prepare 时一次出全，记完后按形态规则自动追加第二步（每列取值 → 函数依赖、互斥、
  码值↔名称 → 追查）；`--stage profile --run` 在内网把 dbkit 当库用（`connect(env, conn) → query(sql)`），4 路并发、
  结果原子落盘、自动记账、有结果的不重跑、只对传输层失败重试，一口气跑到没待跑的；中断了再跑接着来。
  模型读画像报告（意外清单、留给你的问题），点名要深挖的（`--stage ask` 问到了才出），再把自己的疑问写成 SQL 执行、
  `--try` 先试算再落账，每次检查写一句能判真假的主张（如 `key_cnt = row_cnt`），`--stage log --claim` 记一笔，工具按结果算真假并留证。
  **画像对象是资产自己**：资产是 `_i` 视图就跑视图（两个 f 表 union 成一个 i 的，对着 f 跑和资产不一样），
  `_i` 没被认出来时 prepare 会打 `[注意]`。
- **只守两条底线，其余只提醒**：列要全（没归族的列是缺口）；查没查数据要如实——**画像完成度在门槛里**：
  "已验证"要求全景必做的语句每条都有下落（已记，或跳过并写了原因）、每条意外都有下文（引用解释 / 进矛盾 / 标为不是问题）、
  粒度键恰好被一笔成立的检查验证过。画像有一本账（已记 / 跳过 / 待跑），说明书随时能出，缺口和提醒写在抬头；
  没有待确认清单——只有矛盾才提醒。
- **说明书只说这张表自己的情况**：这张表和别的表怎么连，资产级不知道，也不记（见下一节）；工具把自己从
  知识草稿里取的加工事实（目标表、来源表、加工里的关联）补进说明书。网页视图 `asset_manual.html` 从 json 渲染。

```
python dws-pipeline-analyzer/run.py analyze --input 制品目录 --output ./output/      # 逆向技能：落知识草稿，打印「输出目录」
python dws-asset-ontology/run.py --asset-dir output/DWB_XXX                        # 本体技能：概要 + 骨架 + 全景画像第一步（画像对象、并打印下一步）
python dws-asset-ontology/run.py --asset-dir output/DWB_XXX --stage profile --run   # 脚本直接驱动 dbkit（当库用，4 路并发）跑完待跑的画像、落盘、记账
python dws-asset-ontology/run.py --asset-dir output/DWB_XXX --stage profile         # 画像台：账（完成度）、意外清单、留给你的问题、每列一行
python dws-asset-ontology/run.py --asset-dir output/DWB_XXX --stage log --kind 唯一性 --fields F001,F128 --claim "key_cnt = row_cnt" --purpose "…" --sql "…" --result-file r.txt
python dws-asset-ontology/run.py --asset-dir output/DWB_XXX --stage render          # 出 asset_manual.json / .html（与 asset_report.html 同级）
```

三个技能都不依赖斜杠命令。三步流程、分工、一个样例写在 `dws-asset-ontology/SKILL.md`；
说明书的结构与记检查的写法用 `--stage schema` 看。

### 9. 对象语义模型·对象视角（对象本体技能 `dws-object-ontology`）

资产说明书回答"**这张表是什么**"；对象本体技能回答"**这些表描述了哪些对象、表和表怎么连**"——出一张**网状的对象语义模型**
`object_model.json`（网页 `object_model.html` 从它渲染；v1.46 起是网，不再是围着中心的星型）。内网实测发现：按业务给的分组做出来的星型画错了连接——审批产品属于机会点
这一圈，但它直接连着的是审批，和机会点是经审批串起来的；对象一多，"机会点—客户"这种关系还会在两个对象里各写一遍。
所以改成：**网是本体，对象是网上的圈**。

- **节点是表，对象是一圈表 + 定义**。关系按数据画，对象按业务圈——圈画大画小不影响边。
- **底料是"指向"：哪张表的哪一列装的是哪个对象的标识、对到对象的哪一列**（带角色名：所属机会点 / 审批人 / 客户经理；
  绝大多数表在库里没有主键，这一列由模型按说明书和跨表事实定）。模型只写这个；
  边（只到主表）、直连（同一个对象的任意两组键可以直接 join，不必经过主表）、悬空（没有主表的对象）都是工具从指向推出来的。
  一个身份好几列是一条边、几组键，边不会按列对膨胀。没有主表的对象（员工、组织这类没做过资产分析的维度）是虚节点，
  有两组以上指向时做两两对照的弱验证。
- **对象由模型划**：先找锚（粒度键去掉分区列后只剩一列的表是被指向的身份）、再归表（每张表问"它的行离开哪个身份就没意义"）、
  后起名。工具只给事实（老家、候选指向按 加工里已关联 > 血缘同源 > 同名 排），骨架只预填显而易见的。
- **200+ 张表也是一个对象一批**：`--stage inspect --object 键列名` 看一页，改好一块 `--stage put --file 块.json` 合并进网；
  指向检查一个对象一条语句（每组指向一行：行数 / 非空值 / 去重 / 能在主表找到 / 匹配率），结果按编号存、`--stage log-profile` 记下，
  指向的状态由工具算（全部匹配 / 阈值内 / 没对上 / 没验）。重活在各张表的资产说明书，网这层反而轻。

**对象级在资产级的上一层**：放着几张表的资产目录的文件夹就是**网目录**（资产目录直接放着、或隔一层业务文件夹都认），只需指定它：

```
机会点域/                     ← 网目录：只需指定它
├── DWB_OPP_INFO_D/            ← 资产目录（/analyze 的输出目录，asset_manual.json|html 都在里面）
├── 审批/DWB_OPP_APPROVAL_D/   ← 隔一层业务文件夹也认
├── …
├── object_model.json|html     ← 对象语义模型（网），与资产目录同级
└── _internal/object/          ← 过程件
```

**层级有先后**：资产级一次只看一张表，不知道表和表的关系（说明书里不记）；资产之间的关系在对象级才找。

- **只守两条底线**：每张表都有归属（恰好归进一个对象，名字引用能落地，每张表的说明书都已验证）；查没查数据要如实
  （对象升到「已验证」要求主表的说明书已验证、指进来的指向都验过）。其余只提醒，模型随时能出。
- **全网是对象地图**：圆盘是对象（实心有主表、虚线是没主表的维度），围着它的小圆是它下面的资产（双圈是主表）；箭头从存着对方标识的
  对象指向被指的，边上写不超过 4 个字的关系名（模型起的）。按角色分三层排布（核心在中心），同一份数据每次画得一样；悬停一个对象才展开
  它的资产标签和表级连线（哪列 → 哪列）。表级的全量关系看矩阵页；
  线路图把装了同一个对象的表串在一条线上（同线任意两站直达）；矩阵页同一列里有两张表就能直连；抽屉和说明书里也列着。

```
python dws-object-ontology/run.py --object-dir output/机会点域                 # 认出下面的资产目录并登记 + 跨表事实 + 骨架
python dws-object-ontology/run.py --object-dir output/机会点域 --stage put --file 块.json   # 一块一块放：对象块（成员 + 指向）、动作与问题
python dws-object-ontology/run.py --object-dir output/机会点域 --stage drop --object 名       # 删一块（自动 check）
python dws-object-ontology/run.py --object-dir output/机会点域 --stage check   # 缺口与提醒 + 按指向起草检查语句
python dws-object-ontology/run.py --object-dir output/机会点域 --stage log-profile --result-file _internal/object/profile/results
python dws-object-ontology/run.py --object-dir output/机会点域 --stage render   # 出 object_model.json / .html
```

资产目录散在别处、不在同一个文件夹下时，用 `--assets {资产目录1},{资产目录2},…` 逐个指定。
样例（合成资产）：`docs/samples/object_level/` 本身就是一个网目录——五张表推成 6 个对象（机会点、客户、审批单有主表；
产品、客户经理、区域只有指向它们的列）、12 条指向、7 条边，`object_model.html` 是给人看的视图（全网图、对象子图、线路图、矩阵、
动作、数据验证）。三步流程、分工写在 `dws-object-ontology/SKILL.md`；模型的结构用 `--stage schema` 看。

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
