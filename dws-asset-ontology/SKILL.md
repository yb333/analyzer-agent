---
name: dws-asset-ontology
description: |-
  资产本体技能：回答「这个数据资产是什么」，产出资产说明书（语义视角）asset_manual.md 与本体卡——
  用本体的词汇说清一行是什么（对象/事件/观测）、关于哪个对象、有哪些属性、连着谁，每条陈述带证据。
  输入是证据包 pack.json（由逆向技能 dws-pipeline-analyzer 的 run.py evidence 从制品目录导出）；
  没有证据包就先让逆向技能导出。模型是分析师：自己看证据、自己判断、自己写 SQL 查数据。
  触发——用户说：本体、语义、这个资产是什么、这个资产到底是什么、一行是什么、对象/事件/观测、
  语义说明书、给本体或语义层用、出本体卡。
---

# 资产本体技能（dws-asset-ontology）

## 它做什么

对一张资产回答"**它是什么**"——不是"怎么加工的"（那是逆向技能 `dws-pipeline-analyzer` 的过程视角），
而是用本体的词汇说清楚：一行是什么（对象 / 事件 / 观测），关于哪个对象，有哪些属性，连着哪些对象，
枚举与约束，每条陈述的确认程度与证据，以及没把握的地方。给人看，也给本体/语义消费。

## 先确认输入（AI agent 必读）

本技能**不吃制品目录，只吃证据包** `pack.json`。手头没有就先让逆向技能导出（一次调用）：

```bash
python {dws-pipeline-analyzer 技能目录}/run.py evidence --dir {制品目录} --output ./output/
```

stdout 首行 `pack: {output}/{规则组英文名}/_internal/evidence/pack.json`。把这个路径交给本技能的 `--pack`，
之后所有步骤都是：

```bash
python {skill_dir}/run.py --pack {pack.json} [--stage …]
```

工作目录 = `pack.json` 所在目录。本技能在那里写卡、检查记录和报告；**`pack.json` 只读**。
说明书 `asset_manual.md` 放在资产目录根（与过程视角的 `asset_report.html` 并列）。

## 分工

一条原则：**确定性的动作、能完全准确反映现状的，交给脚本；判断归模型。**

| 谁 | 做什么 |
|---|---|
| 逆向技能 | 解析制品，导出证据包：每列的事实，以及定义性的逻辑——CASE 规则、聚合口径（函数、参数、分组键、过滤）、关联条件 |
| 本技能的工具 | 把证据渲染成概要和字段清单给你看；起草一份**可选**的基础画像 SQL（纯统计）；你每做一次数据检查，它判主张并留证；守形式 |
| 你 | 判断：怎么归族、每列是什么角色、一行是什么、关于哪个对象、连着谁；决定查什么数据、自己写 SQL；写本体卡 |

证据包里的族、角色、行类型都只是**线索**，可能不准。证据包里的"过程视角的理解"（如果有）是另一个
视角写下的**假设**，不是证据。

## 阶段

| `--stage` | 做什么 | 产物 |
|---|---|---|
| `prepare`（缺省） | 出概要、空卡骨架、可选画像脚本，并把概要打到 stdout | `summary.md`、`card_skeleton.json`、`profile.sql` |
| `summary` | 概要打到 stdout | — |
| `fields` | 字段清单，可按来源表 / 转换类型 / 类型族 / 用法 / 列名线索筛；`--expressions` 附表达式、聚合口径与规则；`--json` 给原始记录 | stdout |
| `inspect` | 单列全部证据、族候选成员、关键字搜索 | stdout |
| `profile` | 重新起草画像脚本（`--dialect dws\|oracle`、`--scope`） | `profile.sql` |
| `schema` / `checks` | 本体卡的结构、数据检查的记录约定（不用带 `--pack`） | stdout |
| `log` | 记一笔数据检查（类型 + 字段 + 目的 + SQL + 原始结果），工具按结果列别名判主张 | `data_log.jsonl`、`data_evidence.json`、`verification_report.md` |
| `report` | 重判全部检查记录 | `verification_report.md` |
| `validate` / `render` | 本体卡形式校验 / 渲染说明书 | `asset_manual.md` |

**数据验证必须做，由模型决定查什么**：整理到有疑问的地方，自己写 SQL、经库访问能力执行，
每次检查用 `--stage log` 记一笔。没查过数据的卡只能停在草稿。本技能不连库。

完整流程、硬规则与常见退回原因见 `{skill_dir}/references/ontology_workflow.md`（动手前先读）。
退出码：0 成功 / 1 形式校验不过或探查无结果 / 2 参数错误（含证据包缺失或形态不符）。

## 禁止事项

- 不自己解析 SQL / DDL，不读逆向技能的过程件；事实从概要和 `--stage fields` / `--stage inspect` 来
- 不改写 `pack.json`；证据包形态不对（schema 不是 0.2）就回去重新导出，不猜旧形态
- 替数据说话：没实际执行过检查、没有检查记录，不得填结果或写"数据坐实"
- `human`（定案）不由模型写——定案由人

## 移植说明

本技能**零第三方依赖**（只靠 Python 标准库），与逆向技能各自独立安装；两者之间只有 `pack.json` 这一个文件。
放到目标平台的技能目录即可（如 `.agents/skills/dws-asset-ontology/`、`.dsh/skills/`，只扫一层，不要嵌套）。
不依赖斜杠命令。
