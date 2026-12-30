---
name: dws-object-ontology
description: |-
  对象本体技能：回答「这些表描述了哪些对象、表和表怎么连」，端到端产出一张网状的对象语义模型 object_model.json（+ 从它渲染的 html）——
  每个对象是什么、圈了哪些表、哪张表的哪一列指向它、每条信息带依据，并用数据验证。
  输入是各表的资产说明书（资产本体技能 dws-asset-ontology 的产出）；哪张表没有就先跑那个技能（本技能负责到底）。
  模型是分析师：读按"指向"分页的跨表事实、自己判断、一块一块写、自己写 SQL 用 dbkit 查数据；工具只拼事实、起草指向检查、记账、推网、提醒、渲染，不解析 SQL。
  触发——用户说：对象语义模型、对象级、这些表是哪些对象、表和表怎么连、给一组表建对象、对象网。
---

# 对象本体技能（dws-object-ontology）

对一组表回答"**它们描述了哪些对象、怎么连**"，写成一张**对象语义模型（网）** `object_model.json`（HTML 从它渲染，不出 Markdown）：每个对象是什么、圈了哪些表、
哪张表的哪一列指向它、身上会发生什么。给人看，也给别的模型看——终极用法是别的模型拿着它，把用户的问题换成 SQL 去答问。

## 分工（先读这一节）

- **引擎**（逆向技能的脚本）把制品解析成事实；**资产级**（资产本体技能）把每张表写成**资产说明书**；两层都是单一真相。
- **对象级**（本技能）读各表的资产说明书，找出表和表之间的关系。**资产之间的关系到这一层才找。**
- **你**读懂跨表事实，判断哪些表是同一个对象、哪一列指向谁、角色叫什么，自己写 SQL 去查数据。判断归你。
- **工具**只做四件事：把各表说明书拼成跨表事实并按"指向"分页；按你写的指向起草检查 SQL；给检查记账算真假；按指向推出整张网、提提醒、渲染。
  **工具不解析 SQL，也不拦你出稿。**

哪张表的说明书缺事实，是资产级的事，不要自己去读 SQL 原文。

## 网长什么样（三句话）

- **节点是表，对象是一圈表 + 定义。** 关系按数据画，对象按业务圈：审批产品归在机会点这一圈里，但它的边连到审批，不硬凑到主表。
- **底料是"指向"：哪张表的哪一列装的是哪个对象的标识、对到对象的哪一列 `to`**（带角色名：所属机会点 / 审批人 / 客户经理）。
  绝大多数表在库里没有主键，`to` 由你按说明书和跨表事实来定，别指望库里的主键。边只到主表（老家：一行一个对象的那张表）；
  同一个对象的任意两组键可以直接 join、不必经过主表——这一条工具替你算，不存路径。
- **一个身份好几列**（创建人、审批人、客户经理都指向员工）是一条边、几组键；没有主表的对象（员工、组织这类没做过资产分析的维度）
  是网上的虚节点：指着它的表都连上去，有两组以上指向时工具起草两两对照的弱验证。

## 三步走

### 第 0 步：拿到网目录

网目录 = 放着几张表的资产目录的文件夹（直接放着，或隔一层业务文件夹）：

```
机会点/                           ← 网目录：只需指定它
├── DWB_OPP_INFO_D/               ← 资产目录（/analyze 的输出目录；asset_manual.json|html 都在里面）
├── 审批/DWB_OPP_APPROVAL_D/      ← 隔一层业务文件夹也认
├── …
├── object_model.json|html         ← 对象语义模型（JSON + 从它渲染的 HTML），技能出在这里
└── _internal/object/             ← 过程件
```

哪张表还没有资产说明书，技能会停下来并打印要跑的命令（那个技能自己会先调 /analyze）：

```bash
python {dws-asset-ontology 技能目录}/run.py --asset-dir {网目录}/{资产目录}
```

资产目录散在别处（不在网目录下）时才用 `--assets {资产目录1},{资产目录2},…` 逐个指定；之后每条命令都是 `python {skill_dir}/run.py --object-dir {网目录} --stage …`。
每个阶段做完，工具都会打印**下一步**。

### 第 1 步：读 + 圈对象 + 认指向（一个对象一批）

```bash
python {skill_dir}/run.py --object-dir {网目录}                               # 登记表 + 跨表事实 + 骨架（只预填显而易见的）
python {skill_dir}/run.py --object-dir {网目录} --stage inspect --object 键列名   # 一个老家一页：谁指着它、证据是什么、预填的块
python {skill_dir}/run.py --object-dir {网目录} --stage inspect --asset 表名 | --column 列名 | --search 关键字
python {skill_dir}/run.py --object-dir {网目录} --stage schema               # 结构说明 + 怎么记检查（不用带 --object-dir）
```

200 张表也是一个对象一批地做，每批只看一页：

1. **先找锚**：老家 = 粒度键去掉分区列后只剩一列的表，那一列是一个身份的键；被别的表指着的锚多半是一个对象（概要里的老家表）。
2. **再归表**：每张表问一句"它的行离开哪个身份就没意义"——离开机会点就没意义的（方案、预测、审批产品）归机会点的 `members`；自己有身份、被多个对象引用的（客户、产品）独立成对象。一张表只归一个对象。
3. **认指向**：指着它的列（候选按 加工里已关联 > 血缘同源 > 同名 排）哪些真的装的是它的标识，写进它的 `pointers`，各带角色名（默认取列的中文名）、
   `to` 写对到对象的哪一列（有主表就是主表里那一列；没有主表写逻辑列名）。同名不同义的（机会点的 manager_id 和客户的 manager_id）不要硬凑。
4. **后起名**：对象名用业务叫法，定义、状态、分类照各表说明书里的事实写。没有主表的对象照样建（`source` 写 null）。
   对象之间的关系也起名：工具按指向列出哪几对对象有关系、各自的角色（骨架 `relations`、`--stage check` 都有），你给每一对起一个**不超过 4 个字**的名字
   （归属 / 申请 / 转化 / 负责），写一块 `{"relations": [{"from": "审批单", "to": "机会点", "name": "转化"}]}` put 进去（from 是存着对方标识的那一方）。
5. **一块一块放进网**：把 `model_skeleton.json` 里那一块复制出来改（或照 `inspect --object` 打出的预填块改），存成块.json：

   ```bash
   python {skill_dir}/run.py --object-dir {网目录} --stage put --file 块.json     # {"object": {…}}：同名替换，其余追加；顺手列缺口和提醒
   ```

   动作、问题、说明另写一块 `{"actions": […], "issues": […], "notes": […]}`，同样 put。**对象与动作用名字互相引用，不设编号。**
   删一块：`--stage drop --object 名`（或 `--action 名`），删完自动 check；删掉的语句编号不给别的用。

每条信息写上依据 `evidence` 和确认程度 `confirmation`：`static`（从各表说明书的事实得出）或 `data`（数据验证过，evidence 里写检查编号，如 O003）。

```bash
python {skill_dir}/run.py --object-dir {网目录} --stage check      # 列缺口和提醒；按你写的指向起草检查语句（一个对象一条）
python {skill_dir}/run.py --object-dir {网目录} --stage render     # 出 object_model.json / .html（随时能出）
```

### 第 2 步：查数据（必做）

1. **指向检查**（工具起草）：`check` 之后 `_internal/object/profile/` 下每个有主表、有指向的对象一个文件，每组指向一行（行数 / 非空值 / 去重 / 能在主表找到 / 匹配率），
   按 `列 = 主表的 to 列` 关联；没有主表、有两组以上指向的对象一个文件做弱验证（两两对照：共同的取值数、命中率）。必带条件里的 `<数据日期>` 已经换好
   （各表最新分区；要指定就 `--stage check --date YYYY-MM-DD`），两侧类型不同的按文本比。用 **dbkit** 逐个执行，**结果选 JSON 输出、原样存成** `profile/results/编号.json`，记下：

   ```bash
   python {skill_dir}/run.py --object-dir {网目录} --stage log-profile --result-file _internal/object/profile/results
   ```

   默认主张是全部匹配（每个值都在主表里）。想表达"基本能匹配、有少数例外"，重记那一条并带阈值：`--result-file …/S001.json --claim "all(match_rate >= 0.99)"`
   ——阈值内算**通过**，不是告警；真有问题（这组键不能用于取数）才标 `reliable: false` 并写 `issue`，那才是含告警。
2. **自己的疑问**：画像答不了的问题（反向基数、冗余副本一不一致、回写全不全），写 SQL，结果 JSON 存成 `r1.json`。**先试算再落账**：

   ```bash
   python {skill_dir}/run.py --object-dir {网目录} --stage log --try --kind 冗余一致性 --tables 表A,表B --claim "diff_cnt = 0" --purpose "…" --sql "SELECT …" --result-file r1.json
   ```

   恒等式（引用完整性、重算）写精确主张 `orphan_cnt = 0`；实测 + 阈值写范围 `max(n) / sum(n) < 0.9`。看完去掉 `--try` 落账。
3. **没对上的要有下文**：指向检查里有值在主表里找不到——这组键不能用于取数就在那一条标 `reliable: false` 并写 `issue`；指向错了就改；按阈值记也行。
   不成立的检查是真发现 → 改模型或写进 `issues`，在依据里引用它的编号；SQL 写错了 → 改了重查。
4. 回头改块、`--stage put`、`--stage check`。

最后向用户汇报：模型路径、状态、一句话结论（有几个对象、表和表怎么连）、做了哪些检查、有哪些矛盾。用大白话，拿具体的表举例。

## model.json 长什么样（节选）

```json
{
  "schema_version": "2.0",
  "objects": [
    {"name": "机会点", "definition": "一个可能成交的销售机会……", "source": "DWB_OPP_INFO_D", "key": {"name": "机会点编号", "column": "opp_id"},
     "grain": "每个机会点一行", "members": [{"asset": "DWB_OPP_INFO_D", "role": "主表"}, {"asset": "DWB_OPP_PLAN_D", "role": "方案明细"}],
     "pointers": [{"asset": "DWB_OPP_PLAN_D", "column": "opp_id", "to": "opp_id", "role": "所属机会点", "reliable": true, "evidence": ["方案表的加工里关联过…"]}],
     "state": [], "classifications": [], "evidence": ["…"], "confirmation": "static"},
    {"name": "客户", "source": "DIM_CUSTOMER", "key": {"column": "cust_id"}, "members": [{"asset": "DIM_CUSTOMER", "role": "主表"}],
     "pointers": [{"asset": "DWB_OPP_INFO_D", "column": "cust_id", "role": "所属客户"}, {"asset": "DWB_OPP_PLAN_D", "column": "cust_id", "role": "建方案时的客户"}]},
    {"name": "产品", "source": null, "key": {"column": "prod_code"}, "members": [], "pointers": [{"asset": "DWB_OPP_INFO_D", "column": "prod_code", "to": "prod_code", "role": "针对的产品"}]}
  ],
  "actions": [{"name": "审批通过并转化", "acts_on": "机会点", "effect": "创建对象，并把机会点指向来源审批单",
               "recorded_in": [{"asset": "DWB_OPP_APPROVAL_D", "columns": ["approve_date", "opp_id"]}], "basis": "事件记录", "evidence": ["…"]}],
  "issues": [{"kind": "引用悬空", "text": "预测表有 3 行挂不到机会点", "affects": ["机会点"], "evidence": ["O006：orphan_rate=0.0045"]}],
  "relations": [{"from": "审批单", "to": "机会点", "name": "转化"}, {"from": "机会点", "to": "客户", "name": "归属"}]
}
```

## 全网页怎么读

对象地图：圆盘是对象（实心有主表、虚线是没主表的维度，在最外圈），围着它的小圆是它下面的资产（双圈是主表）；箭头从存着对方标识的对象指向被指的，
边上写关系名。悬停一个对象展开它的资产和表级连线（哪张表的哪列 → 对方主表的哪列），点对象看这一圈，点连线看依据。

## 工具只守两条底线，其余只提醒

- **每张表都有归属，且依据是校验过的**：每张表恰好归进一个对象的 `members`；每张表的资产说明书都已验证；表名、列名、对象名、动作名都要真存在，对象名不能重，一列只能指向一个对象，主表的键要在主表的粒度键里。
- **查没查数据要如实**：对象升到「已验证」要求主表的说明书已验证、指进来的每个指向都有一笔有结论的指向检查（全部匹配、阈值内、或标了失效并写了原因）；写了 `data` 的其它信息要引用一笔有结论的检查。
  没有主表的对象不做这道门槛：它们是虚节点，弱验证（多列指向互相对照）跑不跑都不拦。

其余都只是**提醒**，写在说明书抬头，不影响出稿：成员表没直接连到主表、关系列还没归指向、角色名没写、没写依据、没写基数。

## 移植说明

本技能**零第三方依赖**（只靠 Python 标准库），不 import 资产级技能的代码；两者之间只有各表的 `asset_manual.json`。
放到目标平台的技能目录即可（如 `.agents/skills/dws-object-ontology/`、`.dsh/skills/`，只扫一层，不要嵌套）。
不依赖斜杠命令。退出码：0 成功 / 1 读不了说明书或模型 / 2 参数错误。
