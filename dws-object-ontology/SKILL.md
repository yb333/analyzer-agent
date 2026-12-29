---
name: dws-object-ontology
description: |-
  对象本体技能：回答「一组表描述的对象是什么、表和表怎么连」，端到端产出对象语义模型 object_model.md——
  说清对象是什么、有哪些属性和组成部分、和别的对象怎么连（用哪两列、基数多少、键可不可靠）、
  身上会发生什么、每张表在模型里是什么角色，每条信息带依据，并用数据验证。
  输入是各表的资产说明书（资产本体技能 dws-asset-ontology 的产出）；哪张表没有就先跑那个技能（本技能负责到底）。
  模型是分析师：读跨表事实、自己判断、自己写 SQL 用 dbkit 查数据；工具只拼事实、记账、提醒，不解析 SQL。
  触发——用户说：对象语义模型、对象级、这几张表描述的对象、对象怎么连、给一组表建对象。
---

# 对象本体技能（dws-object-ontology）

对一组表回答"**它们描述的对象是什么、怎么连**"，写成一份**对象语义模型** `object_model.md`：对象是什么、
有哪些属性和组成部分、和别的对象怎么连（用哪两列、基数多少、键可不可靠）、身上会发生什么、每张表在模型里
是什么角色。给人看，也给别的模型看——关系存好了，取数路径可以在提问时现算（本层不存路径）。

## 分工（先读这一节）

三层各读各的：引擎落知识草稿 → 资产级出每张表的**资产说明书**（一次只看一张表，不知道表和表的关系）→
对象级（本技能）把各表说明书拼成跨表事实，找出表和表之间的关系。**资产之间的关系到这一层才找。**

- **你**读懂跨表事实，判断哪些表是主数据源 / 组成部分 / 关联对象、怎么连、基数多少，自己写 SQL 去查数据。
  判断归你。
- **工具**只做四件事：把各表说明书拼成跨表事实；起草关联列画像 SQL；给你做的每次检查记账并算真假；
  提提醒、渲染。**工具不解析 SQL，也不拦你出稿。**

事实从各表的资产说明书来，判断归你。哪张表的说明书缺事实，是资产级的事，不要自己去读 SQL 原文。

## 三步走

### 第 0 步：拿到对象目录（一个文件夹 = 一个对象）

对象级在资产级的上一层。这个对象的几张表，各自的**资产目录**（`/analyze` 的输出目录，资产的全部产出都在里面，
包括资产本体技能出的 `asset_manual.json`）放在同一个文件夹下，这个文件夹就是**对象目录**，对象语义模型也放在这里、
和资产目录同级：

```
机会点/                           ← 对象目录：只需指定它
├── DWB_OPP_INFO_D/               ← 资产目录（/analyze 的输出目录；asset_manual.md|json|html 都在里面）
├── DWB_OPP_PLAN_D/
├── …
├── object_model.md|json|html      ← 对象语义模型，技能出在这里
└── _internal/object/             ← 过程件
```

```bash
python {skill_dir}/run.py --object-dir {对象目录}     # 认出下面的资产目录并登记 + 准备；之后每条命令只带 --object-dir
```

资产目录按资产名建（内网的资产是 `_i` 视图就按视图名；里面放制品包、`_f` 表 DDL、`_i` 视图 DDL，`/analyze` 把视图逻辑当最后一步解析、产出落回这个目录）。哪张表还没有资产说明书，技能会停下来并打印要跑的命令（那个技能自己会先调 /analyze）：

```bash
python {dws-asset-ontology 技能目录}/run.py --asset-dir {对象目录}/{资产目录}
```

资产目录不在这个文件夹下（散在别处）时才用 `--assets` 逐个指定：`--object-dir {对象目录} --assets {资产目录1},{资产目录2},…`。
之后每条命令都是 `python {skill_dir}/run.py --object-dir {对象目录} --stage …`。每个阶段做完，工具都会打印**下一步**。

### 第 1 步：读

```bash
python {skill_dir}/run.py --object-dir {对象目录}                              # 跨表事实 facts.md + 空骨架 + profile/（每条语句一个文件），下一步也印出来
python {skill_dir}/run.py --object-dir {对象目录} --stage inspect --column opp_id     # 某列在各表里是什么
python {skill_dir}/run.py --object-dir {对象目录} --stage inspect --asset 表名        # 某张表的要点
python {skill_dir}/run.py --object-dir {对象目录} --stage inspect --search 关键字
```

读的时候带着这些问题：

- **哪些表说的是同一个主体**（事实里「按主体分组」）？其中哪张是主数据源——对象标识在它那里唯一？
  其余的表是它的组成部分，还是别的对象（关联对象）的数据源？
- **同名列是不是同一个东西**：物理来源相同是线索；不同的看含义，用数据验证。没有字段可连的两张表不要硬凑，如实写明。
- **「加工里已关联的」是最硬的证据**：某张表自己的加工里就把两列连过。
- **粒度键相同的表**（事实里单列一节）多半是同一份数据（视图与底表、重复接入）：核对后留一张，另一张在 `sources` 的 note 里注明。
- 一个逻辑节点底下可能有好几张表（比如审批有审批单、审批节点）：节点只建一个，表在 `sources` 里写清挂在哪个节点、是什么、靠哪几列挂。
- 快照表之间的关联通常要带上数据日期。

### 第 2 步：写 model.json

```bash
python {skill_dir}/run.py --stage schema      # 结构说明 + 怎么记检查（不用带 --object-dir）
```

把 `_internal/object/model_skeleton.json` 另存为 `_internal/object/model.json`，照结构说明填：`object`（定义、
主数据源、标识、状态、分类）、`properties`、`parts`、`relations`、`actions`、`sources`（每张输入的表一个角色；一个节点下有多张表时
写 `node` 挂在哪个节点、`node_role` 在节点里是什么、`attach_key` 靠哪几列挂）、`issues`、`notes`。
每条信息写上依据 `evidence` 和确认程度 `confirmation`（`static` 从各表说明书的事实得出 /
`data` 数据验证过，要引用检查编号如 O003）。**关系与动作用名字互相引用，不设编号；关系类型 `kind` 自己起名。**

```bash
python {skill_dir}/run.py --object-dir {对象目录} --stage check      # 列出缺口和提醒
python {skill_dir}/run.py --object-dir {对象目录} --stage render     # 出 object_model.md / .json / .html（随时能出）
```

### 第 3 步：查数据（必做）

用 **dbkit** 执行 SQL，**结果选 JSON 输出，原样存盘**（dbkit 返回的 {ok, data, columns} 整个存下来）。没查过数据的模型停在「草稿」。

1. **先跑关联列画像**：`_internal/object/profile/` 下每条语句一个文件（每张表每个关联列的行数、去重数、空值数，带上该表的
   必带条件；把 `<数据日期>` 换成实际日期）。逐个用 dbkit 执行，每条结果按编号存成 `profile/results/编号.json`，记下：
   ```bash
   python {skill_dir}/run.py --object-dir {对象目录} --stage log-profile --result-file _internal/object/profile/results
   ```
2. **再查自己的疑问**：写 SQL（跨表，带上各表的必带条件），让结果返回数字，再写一句能判真假的主张。**两种记录**：恒等式断言
   （引用完整性、基数、重算）写精确主张 `orphan_cnt = 0`、`diff_cnt = 0`；实测 + 阈值（分布、占比）写合理范围 `max(n) / sum(n) < 0.6`。
   **先 `--try` 试算再落账**（结果在本地，不用再扫库：工具当场算出成立不成立、数据实际是什么）；**两端都有数据的每条关系至少查一笔引用完整性**：
   ```bash
   python {skill_dir}/run.py --object-dir {对象目录} --stage log --try --kind 引用完整性 --tables 表A,表B --claim "orphan_cnt = 0" --purpose "每个方案都能关联到机会点吗" --sql "SELECT COUNT(*) AS orphan_cnt FROM … LEFT JOIN … WHERE …" --result-file r1.json
   ```
   看完去掉 `--try` 落账。想表达"基本能关联、有少数例外"，就写带范围的主张（如 `orphan_rate < 0.01`）。
3. **回头改模型**：成立的检查，在对应信息的 evidence 里写它的编号、confirmation 改成 `data`；不成立的要有下文——恒等式不成立
   是真发现，改模型（基数、键是否可靠）或把问题写进 `issues` 并引用它；阈值不成立就改阈值重记（先 `--try`）。然后 `--stage check`、`--stage render`。

最后向用户汇报：模型路径、状态、一句话结论（这个对象是什么、表和表怎么连）、做了哪些检查、有哪些一致性问题。
用大白话，拿具体的表和列举例。

## model.json 长什么样（节选）

```json
{
  "schema_version": "1.0",
  "object": {"name": "机会点", "source": "DWB_OPP_INFO_D", "definition": "一个可能成交的销售机会……",
             "key": {"name": "机会点编号", "column": "opp_id"}, "grain": "每个机会点一行"},
  "properties": [{"name": "基本信息", "items": [{"name": "机会点名称",
                 "source": {"asset": "DWB_OPP_INFO_D", "family": "P02", "column": "opp_name"}}]}],
  "parts": [{"name": "方案", "kind": "明细", "source": "DWB_OPP_PLAN_D", "key": ["plan_id"], "attach_key": ["opp_id"], "cardinality": "1:N"}],
  "relations": [
    {"kind": "组合", "name": "包含方案", "from": "机会点", "to": "方案", "multiplicity": {"from": "1", "to": "0..N"},
     "keys": [{"from": {"asset": "DWB_OPP_INFO_D", "column": "opp_id"}, "to": {"asset": "DWB_OPP_PLAN_D", "column": "opp_id"}, "reliable": true}],
     "evidence": ["DWB_OPP_PLAN_D 的加工逻辑：[main] INNER JOIN：ods.ods_opp_plan.opp_id = ods.ods_opp_info.opp_id",
                  "O002 每个方案都能关联到机会点（orphan_cnt=0），成立"], "confirmation": "data"},
    {"kind": "关联", "name": "针对产品", "from": "机会点", "to": "产品", "multiplicity": {"from": "0..N", "to": "1"},
     "keys": [{"from": {"asset": "DWB_OPP_INFO_D", "column": "prod_code"}}],
     "target": {"known": false, "note": "本次输入没有产品的数据源"}}],
  "actions": [{"name": "审批通过并转化", "acts_on": "机会点", "effect": "创建对象，并建立关系「来源于审批单」",
               "recorded_in": [{"asset": "DWB_OPP_APPROVAL_D", "columns": ["approve_date", "opp_id"]}], "basis": "事件记录"}],
  "sources": [{"asset": "DWB_OPP_INFO_D", "role": "主数据源"}, {"asset": "DIM_CUSTOMER", "role": "关联对象的数据源"},
              {"asset": "DWB_OPP_PLAN_NODE_D", "role": "组成部分的数据源", "node": "方案", "node_role": "明细", "attach_key": ["plan_id"],
               "note": "方案的审批节点，靠 plan_id 挂在方案表上"}],
  "issues": []
}
```

## 工具只守两条底线，其余只提醒

- **每张表都有角色，且依据是校验过的**：输入的每张表都要在 `sources` 里（不属于这个对象的也写一笔）；每张表的资产说明书都要
  已验证——校验过才能作为依据，不然对象级又得自己跑一遍；名字引用要能落地——表名、
  列名、族编号、关系指向的节点、动作名都要真存在，名字不能重；对象标识列要在主数据源的粒度键里。
- **查没查数据要如实**：写了 `data` 的信息要在 evidence 里引用一笔有结论的检查（成立或不成立都算）。
  「已验证」要求主数据源的资产说明书已验证，且两端都有数据的每条关系都引用了有结论的检查。

其余都只是**提醒**，写在模型抬头，不影响出稿：关系没写关联键或基数、没写依据、引用了不存在的检查编号。

## 移植说明

本技能**零第三方依赖**（只靠 Python 标准库），不 import 资产级技能的代码；两者之间只有各表的 `asset_manual.json`。
放到目标平台的技能目录即可（如 `.agents/skills/dws-object-ontology/`、`.dsh/skills/`，只扫一层，不要嵌套）。
不依赖斜杠命令。退出码：0 成功 / 1 读不了模型或探查无结果 / 2 参数错误（含某张表没有资产说明书、检查记录不合形）。
