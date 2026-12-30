---
name: dws-asset-ontology
description: |-
  资产本体技能：回答「这个数据资产是什么」，端到端产出资产说明书 asset_manual.json（+ 从它渲染的 html）——说清一行是什么、
  怎么取数、每列是什么角色和含义（按族）、度量口径、有哪些矛盾，每条信息带依据，并用数据验证。
  输入是逆向技能 /analyze 留在资产目录里的知识草稿；没有就先调 /analyze（本技能负责到底）。
  一组表描述的"对象"（对象语义模型）不归本技能：交给 dws-object-ontology 技能（它读本技能出的各表 asset_manual.json）。
  模型是分析师：读草稿里的事实和画像、自己判断、自己写 SQL 用 dbkit 查数据；工具只组卷、跑画像、记账、提醒，不解析 SQL。
  触发——用户说：本体、语义、这个资产是什么、一行是什么、资产说明书、语义说明书、给本体或语义层用。
---

# 资产本体技能（dws-asset-ontology）

对一张资产回答"**它是什么**"，写成一份**资产说明书** `asset_manual.json`（给模型、给对象级；`asset_manual.html` 从它渲染，给人看）：
一行是什么、怎么取数、每一列是什么角色和含义（按族）、度量怎么算、哪里有矛盾。终极用法是别的模型拿着它，把用户的问题换成 SQL 去答问。
**不出 Markdown**：交付物只有 JSON + HTML，过程件只有 JSON，报告都打到屏幕上。

## 分工（先读这一节）

- **引擎**（逆向技能的脚本）把制品解析成事实，落成 `{资产目录}/_internal/knowledge_draft.json`，叫**知识草稿**。引擎是单一真相。
- **画像（脚本做广度）**：只陈述确定性的事实，不做任何判断推理——全景扫描由脚本出题、自己跑，模型不判断该查什么。
- **你**读懂事实和画像，解释它们的含义；点名要深挖什么（第二档），答不上来的问题自己写 SQL 去查；最后判断成不成立。
- **工具**组卷、出画像并记账、提提醒、渲染。**工具不解析 SQL，也不拦你出稿。**

一张表和别的表怎么连，不在这份说明书里：资产级一次只看一张表，关系要到对象级（`dws-object-ontology`）才找。

## 字段的角色（每列一个，骨架里预填了初始值，由你改）

| 角色 | 意思 | 线索 |
|---|---|---|
| 关系 | 指向谁——值是另一个对象的标识 | 出现在关联条件里、名字像 xxx_id |
| 维度 | 属于哪一类——取值有限、有码表，用来分组筛选（时间列也算） | 列名像分类、日期列 |
| 标签 | 加工规则打上的判定结果（不管是谁加工的，带过来也算） | 名字像 is_/flag_/ind，Y/N、0/1 |
| 度量 | 可以加总的数 | 聚合 / 透视 / 窗口加工出来的，名字像金额数量 |
| 属性 | 主体自身的描述内容 | 其余的列 |
| 审计 | 加工过程留下的技术字段 | 常量 / 批次变量、列名像审计列 |

粒度不设角色：哪几列在粒度键里，由 `row.grain_fields` 声明。形态（恒空 / 常量 / 枚举 / 标识 / 文本 / 度量 / 时间）
由数据定，画像报告会把角色和形态对不上的列点出来——那是修正角色的信号。

## 三步走

### 第 0 步：拿到资产目录

资产目录 = 逆向技能 `/analyze` 打印的「输出目录」。用户给过就用；没有就先调：

```bash
python {dws-pipeline-analyzer 技能目录}/run.py analyze --input {制品目录} --output ./output/
```

从它的输出里读 `输出目录: …` 那一行。之后每条命令都是 `python {skill_dir}/run.py --asset-dir {资产目录} --stage …`。
每个阶段做完，工具都会打印**下一步**。

### 第 1 步：跑全景画像（脚本做，必做）+ 读

```bash
python {skill_dir}/run.py --asset-dir {资产目录}                               # 概要 + 骨架 + 全景第一步的语句（P0，DDL 就能定的一次出全）
python {skill_dir}/run.py --asset-dir {资产目录} --stage profile --run        # 脚本直接驱动 dbkit 把待跑的一口气跑完（4 路并发、落盘、自动记账）；有结果的不重跑；失败会报出来
python {skill_dir}/run.py --asset-dir {资产目录} --stage profile               # 画像台：账（每条语句的状态、完成度）、意外清单、留给你的问题、每列一行
python {skill_dir}/run.py --asset-dir {资产目录} --stage fields --role 维度    # 筛列：--role/--shape/--from/--usage/--search
python {skill_dir}/run.py --asset-dir {资产目录} --stage inspect --field F012  # 单列：角色、形态、画像
```

1. **画像对象**：prepare 会打印 `画像对象:`——资产自己（资产是 `_i` 视图时就是视图），底表 `_f` 只是事实。打印了 `[注意]` 说明 `_i` 没被认出来，
   画像会对着 `_f` 跑、和资产可能不一样：把 `_i` 的 DDL 放进资产目录重新 /analyze，或 `--table 库.视图名` 指定。
2. **全景两步都是必做**：第一步 P0（行数、每列形态、候选粒度键）prepare 时出全；第一步记完后工具按形态规则自动追加第二步
   （P1 每列取值 → P2 函数依赖、互斥、码值↔名称 → P3 追查），不用你判断。`--run` 在内网把 dbkit 当库用、按优先级一路跑到没待跑的；
   中断了再跑接着来。没有 dbkit 库（`--run` 退出码 2）就用 **dbkit** 逐个执行 `profile/` 下的文件，**结果选 JSON 输出、原样存成** `profile/results/编号.json`：
   ```bash
   python {skill_dir}/run.py --asset-dir {资产目录} --stage log-profile --result-file _internal/ontology/profile/results
   ```
   做多少记多少；跑失败的看它报的原因（SQL 改不了又确实不用跑的 `--skip 编号 --reason "…"`，账上要留痕）。
3. **读画像** `--stage profile`：**画像的账**（全景 N 条：已记 a｜跳过 b｜待跑 c）→ **意外清单**（每条带编号 Uxxxx）→ **留给你的问题** → 每列一行 → 粒度键分析 → 依赖与联动。
   没跑的写"待跑"，不是"没记"。**意外每条要有下文**：在说明书某条的 evidence 里写它的编号并解释、写进 conflicts（evidence 里写编号），
   或 `--stage profile --dismiss 编号 --reason "…"` 标为不是问题。没有下文的，到不了已验证。 **探索到什么程度够**：全景跑完（必做语句都有下落）；每列有角色和形态，可空列写得出"空是什么意思"；每个枚举列有码表、值和表达式 / 注释对得上；没有没下文的意外。
4. **要深挖的，点名出题**（第二档，问到了才出）：报告里带命令的问题照着问，出的语句 `--run` 会接着跑（或执行、记下同上）：
   ```bash
   python {skill_dir}/run.py --asset-dir {资产目录} --stage ask --null-of cert_no   # 这列的空值是不是跟着谁走；--dist-of 列 = 度量的分位
   python {skill_dir}/run.py --asset-dir {资产目录} --stage ask --implies is_vip    # 标签间谁推出谁、谁和谁互斥；--pair 列A,列B = 两列的对应表
   ```

### 第 2 步：写 manual.json

```bash
python {skill_dir}/run.py --stage schema      # 结构说明 + 怎么记检查（不用带 --asset-dir）
```

把 `_internal/ontology/manual_skeleton.json` 另存为 `_internal/ontology/manual.json`，照结构说明填五个要素：
`row` 一行是什么、`access_rules` 取数规则、`catalog` 列目录（每列的角色 `roles` + 按族 `groups`，**每一列恰好属于一个族**，
技术列单独成族；按业务概念归，不要按列顺序切）、`metrics` 度量口径（度量、枚举的码表）、`conflicts` 矛盾。
每条信息写上依据 `evidence` 和确认程度 `confirmation`：`static`（从草稿里的事实得出）或 `data`（数据验证过，要在 evidence 里写检查编号，如 C003）。

```bash
python {skill_dir}/run.py --asset-dir {资产目录} --stage check      # 列缺口和提醒；按声明起草粒度键的标准检查
python {skill_dir}/run.py --asset-dir {资产目录} --stage render     # 出 asset_manual.json / asset_manual.html（随时能出）
```

### 第 3 步：查数据（必做）

1. **标准检查**：`--stage check` 按你声明的粒度键起草了一条 SQL（唯一性；声明 `row.unique_key: false` 的写成"确实重复"），
   用 dbkit 执行、结果存进 `profile/results/`，`--stage log-profile` 记下——状态升到「已验证」就看它。
2. **自己的疑问**：画像里答不了的问题，写 SQL，dbkit 选 JSON 输出存成 `r1.json`。**两种记录，别混着写**：恒等式断言（唯一性、两列一致、按定义重算）
   写精确主张 `key_cnt = row_cnt`、`diff_cnt = 0`；实测 + 阈值写合理范围 `distinct(v) <= 10`、`max(n) / sum(n) < 0.9`。
3. **先试算，再落账**：加 `--try` 只算不记，工具当场告诉你成立不成立、数据实际是什么：
   ```bash
   python {skill_dir}/run.py --asset-dir {资产目录} --stage log --try --kind 重算 --fields F003 --claim "diff_cnt = 0" --purpose "负数行都是冲销吗" --sql "SELECT …" --result-file r1.json
   ```
   看完去掉 `--try` 落账。多行结果按列汇总写 `max(n) < 100`、按行写 `all(cnt > 0)`；判空写 `v is null`；空值行不判违规。
4. **不成立不是结论，是待办**：恒等式不成立 → 改说明书或写进 `conflicts`，在依据里引用它的编号；阈值不成立 → 改阈值重记（先 `--try`）或照原样落账并解释；
   SQL 写错了 → 改了重查。检查报告：`--stage report`。
5. 回头改说明书，`--stage check`、`--stage render`。

最后向用户汇报：说明书路径、状态、一句话结论（这个资产是什么）、画像跑到哪、做了哪些检查、有哪些矛盾。用大白话，拿具体的列举例。

## manual.json 长什么样（节选）

```json
{
  "schema_version": "2.0", "asset": "DWB_CUST_ASSET_D",
  "row": {"one_sentence": "每个客户在每个数据日期一行，汇总其各产品的余额、账户数与持有情况", "subject": "客户", "kind": "observation",
          "grain_fields": ["F001", "F128"], "time_basis": "按日快照", "evidence": ["DDL 主键 (cust_id, data_date)", "C001：唯一性成立"], "confirmation": "data"},
  "access_rules": {"must_filters": [{"condition": "data_date = '<数据日期>'", "why": "按日分区，取数必须限定数据日期", "fields": ["F128"], "evidence": ["DDL：PARTITION BY RANGE (data_date)"]}]},
  "catalog": {
    "roles": {"F001": "关系", "F003": "属性", "F004": "维度", "F005": "维度", "F120": "标签", "F126": "度量", "F129": "审计"},
    "groups": [
      {"id": "P01", "name": "键与数据日期", "meaning": "客户 + 数据日期唯一确定一行", "fields": ["F001", "F128"], "evidence": ["DDL 主键"], "confirmation": "data"},
      {"id": "P02", "name": "客户基本信息", "meaning": "从客户基本信息表带出的属性", "fields": ["F003", "F004", "F006"],
       "nullable_meaning": "企业客户没有个人证件号", "evidence": ["来源都是 ods.ods_cust_info_di", "画像 U9a1c：cert_no 的空值跟着 cust_type 走"]},
      {"id": "P04", "name": "各产品余额", "meaning": "按产品 × 时间口径汇总的账户余额", "fields": ["T01"], "axis": "产品 × 时间口径", "unit": "元", "evidence": ["同一个表达式模板换参数"]}
    ]},
  "metrics": {"measures": [{"name": "各产品余额", "group": "P04", "fields": ["F011"], "definition": "按产品 × 统计口径汇总的账户余额",
                            "template": "SUM(CASE WHEN … THEN t.balance ELSE 0 END)", "additive": "各时间口径之间不可加", "evidence": ["表达式原文"], "confirmation": "static"}],
              "enums": [{"field": "F004", "name": "客户类型", "values": [{"value": "P", "label": "个人"}, {"value": "C", "label": "企业"}],
                         "evidence": ["画像：码值↔名称 cust_type → cust_type_name 一对一"], "confirmation": "data"}]},
  "conflicts": [{"kind": "码表不是一对一", "text": "区域编码 R03 对应两个名称", "fields": ["F002", "F007"], "evidence": ["画像 U3d20：码值↔名称的对应表"]}]
}
```

`fields` 里可以写模板编号（`T01` 代指它的全部成员）。关系与枚举用名字，不设编号。

## 工具只守两条底线，其余只提醒

- **列要全**：每一列都要归进一个族（技术列单独成族）——没归的算缺口。
- **查没查数据要如实**（「已验证」的门槛）：全景必做的语句每条都有下落（已记或跳过并写了原因）；意外清单每条都有下文（被说明书引用 / 进了矛盾 / 标为不是问题）；
  所声明的粒度键恰好被一笔成立的检查验证过；写了 `data` 的信息要引用一笔有结论的检查；不成立的检查都要有下文；声明的枚举取值要和数据一致。

其余都只是**提醒**，写在说明书抬头，不影响出稿：角色或用词不在建议范围、某个族像按列顺序切的、枚举取值在表达式原文
和画像里都找不到、必带条件没提到所列的列、没写依据、矛盾没带依据。

## DDL 没有声明主键、唯一键时怎么办

这是常态。粒度和身份靠这几样定，由数据验证兜底：质量规则里称"主键/唯一"的（读 SQL 原文）、写最终表那一步的 GROUP BY、
MERGE 写入的 ON 条件（`--stage inspect --step {该步}`）、写入形态；画像的**粒度键分析**会告诉你候选键唯一吗、
去掉哪列还唯一、不唯一时加哪列就唯一、每个分区里唯一吗。草稿里没有 DDL 时概要会明说，不要自己猜。

## 移植说明

本技能**零第三方依赖**（只靠 Python 标准库），与逆向技能各自独立安装；两者之间只有知识草稿这一个文件。
放到目标平台的技能目录即可（如 `.agents/skills/dws-asset-ontology/`、`.dsh/skills/`，只扫一层，不要嵌套）。
不依赖斜杠命令。退出码：0 成功 / 1 读不了说明书或探查无结果 / 2 参数错误。
