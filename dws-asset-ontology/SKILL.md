---
name: dws-asset-ontology
description: |-
  资产本体技能：回答「这个数据资产是什么」，端到端产出资产说明书 asset_manual.md——说清一行是什么、
  怎么取数、每列是什么（按族）、度量口径、有哪些矛盾，每条信息带依据，并用数据验证。
  输入是逆向技能 /analyze 留在资产目录里的知识草稿；没有就先调 /analyze（本技能负责到底）。
  一组表描述的"对象"（对象语义模型）不归本技能：交给 dws-object-ontology 技能（它读本技能出的各表 asset_manual.json）。
  模型是分析师：读草稿里的事实、自己判断、自己写 SQL 用 dbkit 查数据；工具只组卷、记账、提醒，不解析 SQL。
  触发——用户说：本体、语义、这个资产是什么、一行是什么、资产说明书、语义说明书、给本体或语义层用。
---

# 资产本体技能（dws-asset-ontology）

对一张资产回答"**它是什么**"，写成一份**资产说明书** `asset_manual.md`：一行是什么、怎么取数、每一列
是什么意思（按族）、度量怎么算、哪里有矛盾。给人看，也给别的模型看——终极用法是别的模型拿着它，
把用户的问题换成 SQL 去答问。

## 分工（先读这一节）

- **引擎**（逆向技能的脚本）把制品解析成事实，落成 `{资产目录}/_internal/knowledge_draft.json`，
  叫**知识草稿**。它负责追（血缘、关联）和拼（DDL、调度、质量规则）。引擎是单一真相。
- **你**读懂这些事实，解释它们的含义；有疑问就自己写 SQL 去查数据。判断归你。
- **工具**只做四件事：把草稿里的事实拼到每一列上给你看；起草一份基础画像 SQL；给你做的每次检查
  记账并算真假；给说明书提提醒、渲染。**工具不解析 SQL，也不拦你出稿。**

事实从知识草稿来，判断归你。草稿缺的事实是引擎的事，不要自己去读 SQL 原文重新解析。
一张表和别的表怎么连，不在这份说明书里：资产级一次只看一张表，关系要到对象级（`dws-object-ontology`）才找。

## 三步走

### 第 0 步：拿到资产目录

资产目录 = 逆向技能 `/analyze` 打印的「输出目录」。用户给过就用；没有就先调：

```bash
python {dws-pipeline-analyzer 技能目录}/run.py analyze --input {制品目录} --output ./output/
```

从它的输出里读 `输出目录: …` 那一行。之后每条命令都是
`python {skill_dir}/run.py --asset-dir {资产目录} --stage …`。每个阶段做完，工具都会打印**下一步**。

### 第 1 步：读

```bash
python {skill_dir}/run.py --asset-dir {资产目录}                               # 概要 + 空骨架 + profile/（每条语句一个文件），下一步也印出来
python {skill_dir}/run.py --asset-dir {资产目录} --stage fields --from ods_cust --usage join   # 筛列
python {skill_dir}/run.py --asset-dir {资产目录} --stage inspect --field F012                    # 单列 / --template T02 / --step step_1
```

筛列参数的取值：`--from` 表名子串；`--usage` join / where / group_by；`--lineage` pass_through / derived /
constant；`--transform` direct / aggregate / window / pivot…；`--hint` identity / measure / category / flag / time。

读的时候带着这些问题：

- **全链路**：`pass_through` 是全链路直取（含义是借来的，看上游）；`derived` 是有加工（含义在这里定义，
  `defined_at` 指明在哪一步）；`constant` 是常量/批次变量；`unknown` 是只在制品包登记。
- **表达式模板相同的列**（T01…）只是一条事实：这些列的表达式是同一个模板换参数。它们是不是一族、
  叫什么，由你判断——可以把一组照用，也可以拆开，也可以自己把别的列归成一族。
- **身份候选、行类型线索**只是线索；称"主键/唯一"的质量规则是哪几列，读它的 SQL 原文。

### 第 2 步：写 manual.json

```bash
python {skill_dir}/run.py --stage schema      # 结构说明 + 怎么记检查（不用带 --asset-dir）
```

把 `_internal/ontology/manual_skeleton.json` 另存为 `_internal/ontology/manual.json`，照结构说明填五个
要素：`row` 一行是什么、`access_rules` 取数规则、`catalog` 列目录（按族，**每一列恰好属于一个族**，
技术列单独成族）、`metrics` 度量口径、`conflicts` 矛盾。每条信息写上依据 `evidence` 和确认程度
`confirmation`：`static`（从草稿里的事实得出）或 `data`（数据验证过，要在 evidence 里写检查编号，如 C003）。

```bash
python {skill_dir}/run.py --asset-dir {资产目录} --stage check      # 列出缺口和提醒
python {skill_dir}/run.py --asset-dir {资产目录} --stage render     # 出 asset_manual.md / asset_manual.html（随时能出）
```

**没有待确认清单**：输入的事实是稳定的，产出就是确定的；只有事实之间对不上才写进 `conflicts`，
每条带依据。背景资料（建设背景、设计思路）能读就读，记在 `background` 里用在了哪条信息上。

### 第 3 步：查数据（必做）

用 **dbkit** 执行 SQL。没查过数据的说明书停在「草稿」。

1. **先跑基础画像**：`_internal/ontology/profile/` 下每条语句一个文件（行数和各列的非空数/去重数/最小最大；第一行就是 SELECT）。
   逐个用 dbkit 执行，每条结果按编号存成 `profile/results/编号.txt`，记下：
   ```bash
   python {skill_dir}/run.py --asset-dir {资产目录} --stage log-profile --result-file _internal/ontology/profile/results
   ```
2. **再查你自己的疑问**：写 SQL，让结果返回数字，再写一句能判真假的主张（列名就是结果别名；多行结果按列汇总写 `max(n) < 100`、
   `sum(diff_cnt) = 0`，按行写 `all(cnt > 0)`）。
   至少对粒度键做一笔唯一性检查——状态升到「已验证」就看它（确实没有唯一键的表：`row.unique_key` 写 false，
   用一笔检查证明它重复，照样能到已验证）：
   ```bash
   python {skill_dir}/run.py --asset-dir {资产目录} --stage log --kind 唯一性 --fields cust_id,data_date --claim "key_cnt = row_cnt" --purpose "每个客户每个日期一行吗" --sql "SELECT (SELECT COUNT(*) FROM (SELECT DISTINCT cust_id, data_date FROM dws.dwb_cust_asset_d)) AS key_cnt, (SELECT COUNT(*) FROM dws.dwb_cust_asset_d) AS row_cnt" --result-file r1.txt
   ```
   工具按结果把主张算成成立 / 不成立 / 判不了。其他常见写法：非空 `null_cnt = 0`、重算 `diff_cnt = 0`、取值 `v in ('个人', '企业')`、引用完整性 `orphan_cnt = 0`。
3. **回头改说明书**：成立的检查，在对应信息的 evidence 里写它的编号、confirmation 改成 `data`；
   不成立的，改说明书（粒度键被否证就改 `row.grain_fields`），或把矛盾写进 `conflicts`；然后 `--stage check`、`--stage render`。

最后向用户汇报：说明书路径、状态、一句话结论（这个资产是什么）、做了哪些检查、有哪些矛盾。
用大白话，拿具体的列举例。

## manual.json 长什么样（节选）

```json
{
  "schema_version": "2.0",
  "asset": "DWB_CUST_ASSET_D",
  "row": {
    "one_sentence": "每个客户在每个数据日期一行，汇总其各产品的余额、账户数与持有情况",
    "subject": "客户", "kind": "observation",
    "grain_fields": ["F001", "F128"],
    "time_basis": "按日快照", "update_frequency": "每日",
    "evidence": ["DDL 主键 (cust_id, data_date)", "C001：客户+日期唯一性成立"],
    "confirmation": "data"
  },
  "access_rules": {
    "must_filters": [{"condition": "data_date = '<数据日期>'", "why": "按日分区，取数必须限定数据日期",
                      "fields": ["F128"], "evidence": ["DDL：PARTITION BY RANGE (data_date)"]}],
    "partition": {"column": "F128", "how_to_pick_latest": "取 data_date 的最大值", "data_range": "", "evidence": []},
    "freshness": "", "counting_notes": "一行是客户 × 日；按客户计数先按 cust_id 去重", "evidence": []
  },
  "catalog": {"groups": [
    {"id": "P01", "name": "键与数据日期", "aliases": [], "meaning": "客户 + 数据日期唯一确定一行", "role": "identity",
     "fields": ["F001", "F128"], "axis": "", "unit": "", "nullable_meaning": "", "evidence": ["DDL 主键"], "confirmation": "static"},
    {"id": "P04", "name": "各产品余额", "aliases": [], "meaning": "按产品 × 统计口径汇总的账户余额", "role": "measure",
     "fields": ["F011", "F012"], "axis": "产品 × 时间口径", "unit": "元", "nullable_meaning": "", "evidence": ["同一个表达式模板换参数"], "confirmation": "static"}
  ]},
  "metrics": {
    "measures": [{"name": "各产品余额", "group": "P04", "fields": ["F011"], "definition": "按产品 × 统计口径汇总的账户余额",
                  "template": "SUM(CASE WHEN … THEN t.balance ELSE 0 END)", "additive": "同一客户各时间口径不可加",
                  "unit": "元", "evidence": ["表达式原文"], "confirmation": "static"}],
    "enums": [{"field": "F005", "name": "客户类型名称", "values": [{"value": "个人", "label": "个人"}, {"value": "企业", "label": "企业"}],
               "evidence": ["表达式里的 CASE 字面量"], "confirmation": "static"}],
    "rules": []
  },
  "conflicts": []
}
```

## 工具只守两条底线，其余只提醒

- **列要全**：没归进任何族的列是**缺口**，`--stage check` 会全量列出。
- **查没查数据要如实**：「已验证」要求你声明的粒度键恰好被一笔成立的检查验证过；写了 `data` 的信息
  要引用一笔有结论的检查（成立或不成立都算——否证也是验证）。

其余都只是**提醒**，写在说明书抬头，不影响出稿：用词不在建议范围、枚举取值在表达式原文和记下的实际
取值里都找不到、必带条件没提到所列的列、没写依据、矛盾没带依据。

## DDL 没有声明主键、唯一键时怎么办

这是常态。粒度和身份靠这几样定，由数据验证兜底：质量规则里称"主键/唯一"的（读 SQL 原文）、写最终表
那一步的 GROUP BY、MERGE 写入的 ON 条件（`--stage inspect --step {该步}`）、写入形态（分区覆写 + 粒度键
含时间列 → 观测；MERGE → 对象当前态；追加 → 事件）。草稿里没有 DDL 时概要会明说，不要自己猜。

## 移植说明

本技能**零第三方依赖**（只靠 Python 标准库），与逆向技能各自独立安装；两者之间只有知识草稿这一个文件。
放到目标平台的技能目录即可（如 `.agents/skills/dws-asset-ontology/`、`.dsh/skills/`，只扫一层，不要嵌套）。
不依赖斜杠命令。退出码：0 成功 / 1 读不了说明书或探查无结果 / 2 参数错误。
