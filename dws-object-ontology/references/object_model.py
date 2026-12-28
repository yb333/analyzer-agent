#!/usr/bin/env python3
"""object_model —— 对象语义模型的结构化内容（model.json）：结构说明、空骨架、提醒、渲染。

模型由模型从头写：对象是什么、哪些表是主数据源 / 组成部分 / 关联对象、关系怎么连、有哪些动作，
都是模型的判断。工具只做四件事，而且前三件同出一个结构定义（SPEC）——说明文档、空骨架、形状检查不会对不上：
    model_schema_doc()          结构说明 + 怎么记检查（`--stage schema` 打给模型看）
    model_skeleton(facts)        一张空骨架，省得手敲括号
    check_model(m, facts, ev)    提醒（不拦）：只守两条底线，其余只提醒
    materialize / render_model / render_html   渲染（json / Markdown / 网页）

两条底线（与资产级同一条规矩）：
    每张表都有角色   输入的每张表都要在 sources 里；名字引用要能落地——表名、列名、族编号、关系指向的节点、
                    动作名都要真存在；对象标识列要在主数据源的粒度键里。做不到是缺口
    查没查数据如实   写了 data（数据验证过）的信息要引用一笔有结论的检查；状态升到「已验证」要求主数据源的
                    说明书已验证（对象标识在主表里是否唯一，沿用那张表的粒度键检查），且两端都有数据的
                    每条关系都引用了有结论的检查
其余一律是提醒。模型随时能出，缺口和提醒写在抬头。关系与动作用名字互相引用，不设编号；不存取数路径。
关系的「验证通过 / 含告警 / 未通过 / 未验证」由工具按引用的检查算，模型不写。

Author: 院博
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path

from object_checks import CLAIM_DOC, check_map, cited_ids
from object_view import ROLE_LABELS

MODEL_SCHEMA_VERSION = "1.0"

CONFIRMATIONS = ("static", "data")
CONFIRMATION_LABELS = {"static": "从资产说明书里的事实得出", "data": "数据验证过"}
CONF_DOC = ("确认程度：static（从各表说明书里的事实得出）或 data（数据验证过，evidence 里要引用检查编号，"
            "如 O003；成立或不成立都算）；不写按 static")
VERIFICATION_LABELS = {"data": "数据验证通过", "data_warn": "验证通过（含告警）",
                       "refuted": "验证未通过", "static": "未做数据验证"}

# ── 结构的唯一出处：说明文档、空骨架、形状检查都从这里生成 ──
# (路径, 类型, 必填, 说明)   类型：str / str[] / obj / obj[] / num；必填的数组可以是为空的
SPEC = [
    ("schema_version", "str", True, f'固定写 "{MODEL_SCHEMA_VERSION}"'),
    ("object", "obj", True, "对象本身"),
    ("object.name", "str", True, "对象名：这组表共同描述的那个对象（各表说明书 row.subject 里最贴切的那个说法）"),
    ("object.definition", "str", True, "定义：一句话说清这个对象是什么"),
    ("object.source", "str", True, "主数据源：哪个资产的说明书把这个对象当作主体（填资产名）"),
    ("object.grain", "str", False, "一行是什么，如「每个机会点一行」"),
    ("object.key", "obj", True, "对象标识"),
    ("object.key.name", "str", False, "标识的业务名，如「机会点编号」"),
    ("object.key.column", "str", True, "标识列：在主数据源里唯一确定一个对象的列名"),
    ("object.identity_in", "obj[]", False, "在各张表里怎么认出它"),
    ("object.state", "obj[]", False, "状态：阶段、结果这类会变的取值"),
    ("object.classifications", "obj[]", False, "分类：按某一列把对象分成几类"),
    ("object.time_basis", "str", False, "时间口径"),
    ("object.count", "num", False, "现有多少个（查过数据才填）"),
    ("object.evidence", "str[]", False, "依据：指向各表说明书里的事实；数据验证过的写检查编号（如 O003）"),
    ("object.confirmation", "str", False, CONF_DOC),
    ("properties", "obj[]", True, "属性，按组：对象自己有的东西"),
    ("parts", "obj[]", True, "组成部分：挂在对象下面的明细 / 度量（它们不是独立的对象）"),
    ("relations", "obj[]", True, "关系：对象和组成部分、关联对象、来源之间怎么连"),
    ("actions", "obj[]", True, "动作：对象身上会发生的事，以及记录在哪"),
    ("sources", "obj[]", True, "数据映射：输入的每张表在模型里是什么角色"),
    ("issues", "obj[]", True, "一致性问题：数据检查发现的、数据与模型对不上的地方，没有就留空数组"),
    ("notes", "str[]", False, "说明：怎么读这份模型"),
]
ITEMS = {
    "object.identity_in": "每项 asset、columns（用它里面的哪几列认出对象）、unique（在这张表里一个对象是否只有一行）、"
                          "how（一句话）",
    "object.state": "每项 name、asset、column（取值列）、code_column（代码列，可省）、values（取值）、"
                    "flow（流转，用 → 写成一行，分叉用 |，如「进行中 → 已赢 | 已输」）、note、evidence、confirmation",
    "object.classifications": "每项 name、by（asset、column）、values（每项 value、count）、evidence、confirmation",
    "properties": "每项 name（组名）、items（每项 name、source（asset、family 族的编号、column）、measure（度量的口径）、"
                  "values、copies（别处的副本：asset、family、note）、evidence、confirmation）",
    "parts": "每项 name、kind（随手写：明细 / 度量 / …）、source（资产名）、grain（这个部分的粒度）、key（它自己的键）、"
             "attach_key（用来挂在对象上的列）、cardinality（如 1:N）、per_object（每个对象平均有几个）、"
             "properties（**数组**，每一项就是一个属性，写法同上面临属性 items 里的一项：name、source、measure、values、"
             "copies…）、carried_copies（表里另带的副本：asset、columns、note）、evidence、confirmation",
    "relations": "每项 kind（类型，自己起名：组合 / 来源 / 关联 / …）、name（关系的名字，别处靠名字引用它）、"
                 "from、to（对象名 / 组成部分名 / 关联对象名）、multiplicity（from、to 两端的基数，如 1 / 0..1 / 0..N）、"
                 "keys（关联键：每项 from（asset、column）、to（asset、column；对端没有数据源时可省）、"
                 "reliable（这组键能不能用于取数）、issue（失效的原因，一句短话）、issue_on（失效的是哪一侧的列：from / to；"
                 "不写就按「不在主数据源里的那一侧」算）、note），"
                 "target（对端没有数据源时：known=false、note）、produced_by / changed_by（哪个动作产生 / 改变这条关系，"
                 "填动作名）、warn（图上标的一句短话）、evidence、confirmation、notes",
    "actions": "每项 name（别处靠名字引用它）、acts_on（作用于谁：对象名或组成部分名）、effect（带来什么改变）、"
               "recorded_in（记录在哪：每项 asset、columns）、basis（依据：事件记录 / 状态快照 / 数据推断，随手写）、"
               "evidence、confirmation、notes",
    "sources": "每项 asset（资产名）、role（角色：主数据源 / 组成部分的数据源 / 关联对象的数据源 / 不属于本对象 …随手写）、"
               "grain（这张表一行是什么，一句话，可省）、node（这张表挂在哪个逻辑节点下面：组成部分名 / 关联对象名 / 对象名——"
               "一个节点下有多张表时才需要写，不写按模型里的引用算）、node_role（它在这个节点里是什么：主表 / 明细 / 扩展 …随手写）、"
               "attach_key（靠哪几列挂在节点的主表上，可省）、note（是重复接入的表就在这里注明）",
    "issues": "每项 kind、text、affects（影响到哪些关系或动作，填名字）、evidence",
}
# 没写就算缺口的必填项（其余必填项没写只提醒）
CORE = ("object.name", "object.source", "object.key.column")
_TYPE_LABEL = {"str": "字符串", "str[]": "字符串数组", "obj": "对象", "obj[]": "对象数组", "num": "数字"}
_KINDS = {"str": str, "str[]": list, "obj": dict, "obj[]": list, "num": (int, float)}
_TEMPLATE = Path(__file__).resolve().parent / "templates" / "object_model_view.html"


# ═══════════════════════════════════════════════════════════════
# 结构说明与空骨架（都从 SPEC 生成）
# ═══════════════════════════════════════════════════════════════

def model_schema_doc() -> str:
    L = [f"# 对象语义模型结构（schema {MODEL_SCHEMA_VERSION}）", "",
         "一组表的资产说明书 → 一份对象语义模型。JSON 对象，由你从头写（`prepare` 阶段会落一份空骨架 "
         "`model_skeleton.json`，另存为 `model.json` 再填）。它回答：这个对象是什么、有哪些属性和组成部分、"
         "和别的对象怎么连、身上会发生什么、每张表在模型里是什么角色。",
         "",
         "**关系与动作用名字互相引用，不设编号；不存取数路径**——路径在提问时从关系里现算。", "",
         "| 字段 | 必填 | 写什么 |", "|---|---|---|"]
    for path, kind, req, doc in SPEC:
        cell = doc + (f"。{ITEMS[path]}" if path in ITEMS else "")
        L.append(f"| `{path}` | {'是' if req else '否'} | {_cell(cell)} |")
    L += ["", "## 关系怎么写", "",
          "- `kind` 自己起名，不设枚举。视图只按关键词决定节点摆在哪一边（来源 / 派生 / 转化类放上边），线型只表达验证与否。",
          "- `multiplicity` 写两端的基数：`1`（恰好一个）、`0..1`（可有可无）、`0..N`（零到多个）、`1..N`（至少一个）。"
          "两端都有数据的关系，基数要用数据查过再写。",
          "- `keys` 可以有多组：能用于取数的 `reliable: true`；失效的（冗余副本过期、回写不完整）标 `reliable: false` "
          "并在 `issue` 里写一句原因。",
          "- 证据分三等，写在 `evidence` 里：各表说明书 `facts.relations` 里有的（加工中已关联）> 物理来源相同（血缘同源）> "
          "只凭同名列、经数据验证。没有字段可连的两张表不要硬凑。",
          "- 对端没有数据源的对象（如只有一列产品代码）照样写关系，`target` 里写 `known: false`，keys 里只写本方那一列。",
          "", "## 工具只守两条底线，其余只提醒（不拦出稿）", "",
          "1. **每张表都有角色，且依据是校验过的**：输入的每张表都要在 `sources` 里（不属于这个对象的也写一笔，role 里说明），"
          "每张表的资产说明书都要已验证（校验过才能作为依据，不然对象级又得自己跑一遍）；"
          "名字引用要能落地——表名、列名、族编号、关系指向的节点、动作名都要真存在，名字不能重复；"
          "对象标识列要在主数据源的粒度键里。做不到是缺口，`--stage check` 会全量列出。",
          "2. **查没查数据要如实**：写了 `data` 的信息要在 evidence 里引用检查编号（成立或不成立都算）。"
          "状态升到「已验证」要求：主数据源的资产说明书已验证，且两端都有数据的每条关系都引用了有结论的检查。",
          "",
          "其余都只是提醒，不影响出稿：必填的数组是空的、关系没写关联键、没写基数、没写依据。模型照样出，提醒写在抬头。",
          "哪些表算同一个对象、关系叫什么、基数是多少，由你判断；概要里「同名列」「加工里已关联的」只是事实。",
          "", CLAIM_DOC]
    return "\n".join(L) + "\n"


def model_skeleton(facts: dict) -> dict:
    """一份空模型：只有结构与输入的表名，不含任何判断。"""
    sk = {"schema_version": MODEL_SCHEMA_VERSION}
    for path, kind, _req, _doc in SPEC[1:]:
        parent, key = _locate(sk, path, create=True)
        parent[key] = {k: v for k, v in (("obj", {}), ("obj[]", []), ("str", ""), ("str[]", []), ("num", None))}[kind]
    sk["sources"] = [{"asset": a["name"], "role": "", "note": ""} for a in facts["assets"]]
    return sk


def load_model(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save_model(model: dict, path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


# ═══════════════════════════════════════════════════════════════
# 小工具
# ═══════════════════════════════════════════════════════════════

def _locate(obj, path: str, create: bool = False):
    """路径 → (所在的容器, 末级键)。上级不是对象（也没让建）时返回 (None, 键)。"""
    parts = path.split(".")
    cur = obj
    for key in parts[:-1]:
        if not isinstance(cur, dict):
            return None, parts[-1]
        if key not in cur or not isinstance(cur[key], dict):
            if create and key not in cur:
                cur[key] = {}
            else:
                return None, parts[-1]
        cur = cur[key]
    return (cur if isinstance(cur, dict) else None), parts[-1]


def _get(model, path: str, default=None):
    parent, key = _locate(model, path)
    if parent is None or key not in parent:
        return default
    v = parent[key]
    return default if v is None else v


def _empty(v) -> bool:
    return v is None or v == "" or v == [] or v == {}


def _strs(v) -> list:
    if v is None:
        return []
    if isinstance(v, str):
        return [v] if v.strip() else []
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v if x is not None and str(x).strip()]
    return [str(v)]


def _items(model, path: str) -> list:
    """对象数组：不是列表就当空，列表里不是对象的项跳过。"""
    v = _get(model, path, [])
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _obj(v) -> dict:
    return v if isinstance(v, dict) else {}


def _items_like(v) -> list:
    """对象数组；写得再随便也尽量读：{"items": […]} 取 items，纯对象取它的值，其余当空。"""
    if isinstance(v, list):
        return [x for x in v if isinstance(x, dict)]
    if isinstance(v, dict):
        if isinstance(v.get("items"), list):
            return [x for x in v["items"] if isinstance(x, dict)]
        return [x for x in v.values() if isinstance(x, dict)]
    return []


def _property_groups(model: dict) -> list:
    """顶层 properties：按组（name + items）；写得扁平（直接列属性，没有分组）也认。返回 [(组名, [属性])]。"""
    groups, flat = [], []
    for g in _items(model, "properties"):
        if "items" in g or "group" in g:
            groups.append((str(g.get("name") or g.get("group") or ""), _items_like(g.get("items"))))
        else:
            flat.append(g)
    return groups + ([("未分组", flat)] if flat else [])


def _cell(text) -> str:
    return str(text if text is not None else "").replace("|", "｜").replace("\n", " ")


def _short(message: str, limit: int = 600) -> str:
    return message if len(message) <= limit else message[:limit] + "…（完整清单见 --stage check）"


def _n(v) -> str:
    if v is None:
        return "未取到"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _c(item: dict, cmap: dict) -> str:
    """确认程度一栏：用词 + 引用到的有结论的检查。"""
    label = str(item.get("confirmation") or "static")
    text = CONFIRMATION_LABELS.get(label, label)
    ids = [i for i in cited_ids(item.get("evidence")) if i in cmap and cmap[i].get("holds") in (True, False)]
    return text + (f"（{'、'.join(ids)}）" if ids and label == "data" else "")


# ═══════════════════════════════════════════════════════════════
# 提醒（不拦）
# ═══════════════════════════════════════════════════════════════

def check_model(model, facts: dict, evidence: dict = None) -> dict:
    """对模型做一遍检查，返回 {gaps, reminders, status, unchecked, key}。

    gaps        缺口：核心没写、输入的表没有角色、名字引用落不了地、标识列不在主数据源的粒度键里
    reminders   提醒：其余一切，不影响出稿
    unchecked   两端都有数据、但还没用数据验证的关系名
    status      verified（没有缺口，标识列已随主数据源的说明书验证，且没有未验证的关系）/ draft
    """
    gaps, reminders, unchecked = [], [], []

    def gap(where, message):
        gaps.append({"where": where, "message": message})

    def remind(where, message):
        reminders.append({"where": where, "message": message})

    cmap = check_map(evidence or {})
    assets = {a["name"]: a for a in facts["assets"]}
    key_info = {"column": "", "in_grain": None, "source_status": ""}
    if not isinstance(model, dict):
        gap("$", "模型必须是 JSON 对象")
        return {"gaps": gaps, "reminders": reminders, "status": "draft", "unchecked": unchecked, "key": key_info}

    # ── 形状：直接从 SPEC 走一遍 ──
    for path, kind, req, _doc in SPEC:
        parent, key = _locate(model, path)
        if parent is None:
            remind(path, "上级不是对象，这一项读不到")
            continue
        v = parent.get(key)
        if _empty(v) or (kind == "str" and isinstance(v, str) and not v.strip()):
            if req and kind in ("str", "str[]"):
                (gap if path in CORE else remind)(path, f"{path} 没写")
            continue
        if not isinstance(v, _KINDS[kind]) or (kind == "num" and isinstance(v, bool)):
            remind(path, f"{path} 应为{_TYPE_LABEL[kind]}，现在是 {type(v).__name__}，按空的读")
    if model.get("schema_version") != MODEL_SCHEMA_VERSION:
        remind("schema_version", f"schema_version 应为 {MODEL_SCHEMA_VERSION}，现在是 {model.get('schema_version')!r}")

    cols = {n: {c["name"].lower(): c for c in a["columns"]} for n, a in assets.items()}
    fams = {n: {g["id"] for g in a["groups"]} for n, a in assets.items()}

    def asset_ok(name, where) -> bool:
        if name in assets:
            return True
        gap(where, f"引用了没登记的表 {name!r}（输入的表：{'、'.join(assets)}）")
        return False

    def column_ok(asset, column, where) -> bool:
        if not asset_ok(asset, where):
            return False
        if str(column or "").strip().lower() in cols[asset]:
            return True
        gap(where, f"{asset} 里没有列 {column!r}（列名见那张表的资产说明书，或 `--stage inspect --asset {asset}`）")
        return False

    def family_ok(asset, family, where) -> bool:
        if not asset_ok(asset, where):
            return False
        if str(family or "").strip() in fams[asset]:
            return True
        gap(where, f"{asset} 里没有族 {family!r}（族的编号见那张表的资产说明书）")
        return False

    def source_ok(s, where) -> None:
        s = _obj(s)
        if column_ok(s.get("asset"), s.get("column"), where):
            if s.get("family"):
                family_ok(s.get("asset"), s.get("family"), where)

    def support(item: dict, where):
        """写了 data 的信息有没有引用一笔有结论的检查；引用的检查存不存在。"""
        conf = str(item.get("confirmation") or "").strip()
        cited = cited_ids(item.get("evidence"))
        for cid in cited:
            if cid not in cmap:
                remind(where, f"引用的检查 {cid} 不存在（编号见 verification_report.md）")
        judged = [c for c in cited if c in cmap and cmap[c].get("holds") in (True, False)]
        if conf == "data" and not judged:
            remind(where, "写了 data（数据验证过），但 evidence 里没有引用有结论的检查——"
                          "在 evidence 里写检查编号（如 O003，成立或不成立都算）；没查过就改回 static")
        if conf and conf not in CONFIRMATIONS:
            remind(where, f"确认程度 {conf!r} 不在 {CONFIRMATIONS} 里，按原样显示")

    no_evidence = []
    prop_items = [(gi, gn, n, it) for gi, (gn, its) in enumerate(_property_groups(model)) for n, it in enumerate(its)]

    def noted(label, item, where):
        if not _strs(item.get("evidence")):
            no_evidence.append(label)
        support(item, where)

    obj = _obj(model.get("object"))
    name = str(obj.get("name") or "").strip()
    parts, relations = _items(model, "parts"), _items(model, "relations")
    actions, sources, issues = _items(model, "actions"), _items(model, "sources"), _items(model, "issues")
    groups = _items(model, "properties")

    def names_of(items):
        return [str(x.get("name") or "").strip() for x in items]

    # ── 名字是引用的键：不能空、不能重 ──
    for label, items in (("组成部分", parts), ("关系", relations), ("动作", actions)):
        names = names_of(items)
        for n, x in enumerate(items):
            if not names[n]:
                remind(f"{label}[{n}].name", f"{label}没写名字——别处靠名字引用它")
        dup = sorted({x for x in names if x and names.count(x) > 1})
        if dup:
            gap(label, f"{label}名重复：{'、'.join(dup)}——名字是别处引用的键，不能重")
    part_names, action_names, rel_names = (set(names_of(x)) - {""} for x in (parts, actions, relations))
    targets = {str(r.get("to") or "").strip() for r in relations if str(r.get("to") or "").strip() not in part_names} - {""}

    def node_ok(x, where) -> bool:
        if x and (x == name or x in part_names or x in targets):
            return True
        gap(where, f"「{x}」不是对象、组成部分，也不是别的关系里出现过的关联对象")
        return False

    # ── 对象 ──
    source, key = str(obj.get("source") or "").strip(), str(_obj(obj.get("key")).get("column") or "").strip()
    if asset_ok(source, "object.source") and key:
        if column_ok(source, key, "object.key.column"):
            main = assets[source]
            in_grain = key.lower() in [g.lower() for g in main["grain"]]
            key_info = {"column": key, "in_grain": in_grain, "source_status": main["status"]}
            if not in_grain:
                gap("object.key.column", f"标识列 {key} 不在主数据源 {source} 的粒度键里（粒度键：{', '.join(main['grain']) or '未写'}）"
                                          "——那样一个对象在那张表里就不止一行；换标识列，或换主数据源")
            elif main["status"] != "verified":
                remind("object.source", f"主数据源 {source} 的资产说明书还是「{main['status'] or '草稿'}」："
                                        "对象标识是否唯一沿用那张表的粒度键检查，它没到已验证，这里也到不了")
    if name and source and assets.get(source, {}).get("subject") not in (None, "", name):
        remind("object.source", f"主数据源 {source} 的说明书说它关于「{assets[source]['subject']}」，"
                                f"而对象名是「{name}」——确认是同一个对象的说法")
    noted("object", obj, "object")
    for n, x in enumerate(_items(model, "object.identity_in")):
        for c in x.get("columns") or []:
            column_ok(x.get("asset"), c, f"object.identity_in[{n}].columns")
    for n, x in enumerate(_items(model, "object.state")):
        noted(f"状态「{x.get('name', '')}」", x, f"object.state[{n}]")
        column_ok(x.get("asset"), x.get("column"), f"object.state[{n}].column")
    for n, x in enumerate(_items(model, "object.classifications")):
        noted(f"分类「{x.get('name', '')}」", x, f"object.classifications[{n}]")
        by = _obj(x.get("by"))
        column_ok(by.get("asset"), by.get("column"), f"object.classifications[{n}].by")

    # ── 属性与组成部分 ──
    for gi, _gn, n, it in prop_items:
        where = f"properties[{gi}].items[{n}]"
        source_ok(it.get("source"), where + ".source")
        for ci, c in enumerate(it.get("copies") or []):
            c = _obj(c)
            if c.get("family"):
                family_ok(c.get("asset"), c.get("family"), f"{where}.copies[{ci}]")
            else:
                asset_ok(c.get("asset"), f"{where}.copies[{ci}]")
    for n, p in enumerate(parts):
        w = f"parts[{n}]"
        asset_ok(p.get("source"), w + ".source")
        for c in list(p.get("key") or []) + list(p.get("attach_key") or []):
            column_ok(p.get("source"), c, w + ".key")
        if isinstance(p.get("properties"), dict):
            remind(w + ".properties", f"组成部分「{p.get('name', '')}」的 properties 应为对象数组（每一项一个属性），"
                                      "现在是对象——已按它的内容读，最好改成数组")
        for k, it in enumerate(_items_like(p.get("properties"))):
            source_ok(it.get("source"), f"{w}.properties[{k}].source")
        for ci, c in enumerate(_items(p, "carried_copies")):
            for col in c.get("columns") or []:
                column_ok(c.get("asset"), col, f"{w}.carried_copies[{ci}].columns")
        if not p.get("attach_key"):
            remind(w + ".attach_key", f"组成部分「{p.get('name', '')}」没写挂在对象上用的列（attach_key）")
        noted(f"组成部分「{p.get('name', '')}」", p, w)

    # ── 关系 ──
    for n, r in enumerate(relations):
        w = f"relations[{n}]"
        nm = str(r.get("name") or "").strip() or f"#{n}"
        if not str(r.get("kind") or "").strip():
            remind(w + ".kind", f"关系「{nm}」没写类型（kind）")
        if str(r.get("from") or "").strip() != name:
            gap(w + ".from", f"关系「{nm}」的 from 必须是对象本身（{name or '未写'}），现在是 {r.get('from')!r}")
        to = str(r.get("to") or "").strip()
        if not to:
            gap(w + ".to", f"关系「{nm}」没写 to（对象的组成部分名，或关联对象的名字）")
        elif to in assets and to not in part_names:
            gap(w + ".to", f"关系「{nm}」的 to「{to}」是一张表的名字——写组成部分的名字，或关联对象的名字（表名记在 keys / source 里）")
        m = _obj(r.get("multiplicity"))
        if not (m.get("from") and m.get("to")):
            remind(w + ".multiplicity", f"关系「{nm}」没写两端的基数（multiplicity：from、to）")
        keys = _items(r, "keys")
        if not keys:
            remind(w + ".keys", f"关系「{nm}」没写关联键——至少写本方用哪一列")
        for ki, k in enumerate(keys):
            kw = f"{w}.keys[{ki}]"
            f, t = _obj(k.get("from")), _obj(k.get("to"))
            if f:
                column_ok(f.get("asset"), f.get("column"), kw + ".from")
            if t:
                column_ok(t.get("asset"), t.get("column"), kw + ".to")
            if k.get("reliable") is False and not str(k.get("note") or k.get("issue") or "").strip():
                remind(kw, f"关系「{nm}」有一组键标了失效，但没写原因（issue / note）")
            if k.get("issue_on") and k.get("issue_on") not in ("from", "to"):
                remind(kw + ".issue_on", f"issue_on 只能写 from 或 to，现在是 {k.get('issue_on')!r}，按 to 算")
        both_sided = str(r.get("to") or "").strip() in part_names or \
            any(_obj(k.get("to")).get("asset") in assets for k in keys)
        cited = cited_ids(r.get("evidence"))
        judged = [c for c in cited if c in cmap and cmap[c].get("holds") in (True, False)]
        noted(f"关系「{nm}」", r, w)
        if both_sided and not judged:
            unchecked.append(nm)
            remind(w, f"关系「{nm}」两端都有数据，但还没用数据验证——查一次引用完整性："
                      "`--stage log --kind 引用完整性 --claim \"orphan_cnt = 0\" --sql \"…\"`")
        for ref in (r.get("produced_by"), r.get("changed_by")):
            if ref and str(ref).strip() not in action_names:
                gap(w, f"关系「{nm}」引用的动作 {ref!r} 不存在（动作名见 actions）")

    # ── 动作 ──
    for n, a in enumerate(actions):
        w = f"actions[{n}]"
        nm = str(a.get("name") or "").strip() or f"#{n}"
        if not node_ok(str(a.get("acts_on") or "").strip(), w + ".acts_on"):
            pass
        for ri, rec in enumerate(_items(a, "recorded_in")):
            for col in rec.get("columns") or []:
                column_ok(rec.get("asset"), col, f"{w}.recorded_in[{ri}].columns")
        if not _items(a, "recorded_in"):
            remind(w + ".recorded_in", f"动作「{nm}」没写记录在哪（recorded_in；确实没有记录就在 notes 里说明）")
        noted(f"动作「{nm}」", a, w)

    if not groups and not prop_items:
        remind("properties", "属性没写成「组（name + items）」或属性列表，读不到")

    # ── 上游的门槛：每张表的资产说明书都要已验证——校验过才能作为依据（用户定调：不然对象级又得自己跑一遍）──
    for name, a in assets.items():
        if a.get("status") != "verified":
            gap("sources", f"表 {name} 的资产说明书还没验证（{a.get('status') or '草稿'}）——校验过才能作为依据：先回到资产本体技能把它验证到已验证")

    # ── 数据映射：每张表都有角色 ──
    covered = {str(s.get("asset") or "").strip() for s in sources}
    lost = [a for a in assets if a not in covered]
    if lost:
        gap("sources", f"有 {len(lost)} 张输入的表在 sources 里没有角色：{'、'.join(lost)}"
                       "——不属于这个对象的也写一笔，在 role 里说明")
    for n, s in enumerate(sources):
        asset_ok(s.get("asset"), f"sources[{n}].asset")
        if not str(s.get("role") or "").strip():
            remind(f"sources[{n}].role", f"表 {s.get('asset', '')} 没写角色（主数据源 / 组成部分的数据源 / 关联对象的数据源 …）")
    # 每张表挂在哪个节点：模型写了 node 的要能落地；不是节点主表的表最好写清靠哪几列挂
    names, where_ = _node_names(model), asset_nodes(model)
    for n, s in enumerate(sources):
        info = where_.get(str(s.get("asset") or "").strip())
        if not info:
            continue
        asset, given, node = s.get("asset", ""), info["node_given"], info["node"]
        if given and given not in names:
            remind(f"sources[{n}].node", f"表 {asset} 的 node「{given}」不是模型里的节点（组成部分名 / 关联对象名 / 对象名），按「{node}」算")
        elif given and info["primary"] and given != info["primary"]:
            remind(f"sources[{n}].node", f"表 {asset} 写着挂在「{given}」下，但它又是「{info['primary']}」的数据源——两处只能留一处，按「{given}」算")
        if info["node_role"] and not info["attach_key"] and given and given != _obj(model.get("object")).get("name"):
            remind(f"sources[{n}].attach_key", f"表 {asset} 是「{node}」的{info['node_role']}，没写靠哪几列挂在它的主表上（attach_key）")
    for g in facts.get("same_grain") or []:          # 粒度键相同的表：行数也相同的多半是同一份数据
        rows = [x.get("rows") for x in g["assets"]]
        if len(rows) > 1 and all(r is not None for r in rows) and len(set(rows)) == 1:
            remind("sources", f"{'、'.join(x['asset'] for x in g['assets'])} 粒度键相同（{', '.join(g['columns'])}）、行数都是 {rows[0]}"
                              "——疑似重复，核对后留一张，另一张在 note 里注明")

    # ── 一致性问题 ──
    for n, i in enumerate(issues):
        w = f"issues[{n}]"
        if not str(i.get("text") or "").strip():
            remind(w + ".text", "一致性问题没写内容")
        if not _strs(i.get("evidence")):
            remind(w, "一致性问题要带依据：哪笔检查、哪个数字")
        for x in i.get("affects") or []:
            if str(x).strip() not in rel_names | action_names:
                gap(w + ".affects", f"影响到的 {x!r} 不是关系名也不是动作名")

    if no_evidence:
        remind("evidence", f"有 {len(no_evidence)} 条信息没写依据：{'、'.join(no_evidence[:12])}"
                           + ("…" if len(no_evidence) > 12 else ""))
    ok = not gaps and key_info["in_grain"] is True and key_info["source_status"] == "verified" and not unchecked
    return {"gaps": gaps, "reminders": reminders, "status": "verified" if ok else "draft",
            "unchecked": unchecked, "key": key_info}


def format_notes(result: dict, limit: int = 500) -> str:
    """提醒清单（人读，带定位）。缺口在前，全量列出；提醒在后。"""
    gaps, reminders = result["gaps"], result["reminders"]
    if not gaps and not reminders:
        return "没有提醒"
    L = []
    if gaps:
        L.append(f"缺口 {len(gaps)} 条（改了才能到已验证）：")
        L += [f"- {g['where']}：{g['message']}" for g in gaps[:limit]]
    if reminders:
        L.append(f"提醒 {len(reminders)} 条（不影响出稿）：")
        L += [f"- {r['where']}：{r['message']}" for r in reminders[:limit]]
    if len(gaps) > limit or len(reminders) > limit:
        L.append(f"…（列得太多，各只显示前 {limit} 条）")
    return "\n".join(L)


# ═══════════════════════════════════════════════════════════════
# 补全工具算的部分 + 渲染
# ═══════════════════════════════════════════════════════════════

def _verification(item: dict, cmap: dict, unreliable: bool) -> str:
    """关系的验证状态由工具算：写了 data 且引用了有结论的检查才算验证过。"""
    if str(item.get("confirmation") or "static") != "data":
        return "static"
    judged = [cmap[c]["holds"] for c in cited_ids(item.get("evidence")) if c in cmap and cmap[c].get("holds") in (True, False)]
    if not judged:
        return "static"
    if not any(h is True for h in judged):
        return "refuted"
    return "data_warn" if (any(h is False for h in judged) or unreliable) else "data"


def enrich_sources(model: dict, facts: dict, object_dir="") -> list:
    """sources：模型写的角色 + 工具补的挂接事实（对象标识列在这张表里是哪几列、是否唯一）与映射到模型的哪些部分。"""
    assets = {a["name"]: a for a in facts["assets"]}
    obj = _obj(model.get("object"))
    key = str(_obj(obj.get("key")).get("column") or "").strip().lower()
    source = str(obj.get("source") or "").strip()
    roles = {str(s.get("asset") or "").strip(): s for s in _items(model, "sources")}
    feeds = _feeds(model)
    where_, twins = asset_nodes(model), _twins(facts)
    out = []
    for a in facts["assets"]:
        s = _obj(roles.get(a["name"]))
        w = where_.get(a["name"], {"node": "", "node_role": "", "attach_key": []})
        anchor = [key] if key and key in {c["name"].lower() for c in a["columns"]} else []
        unique = bool(anchor) and a.get("unique_key") is not False and all(c in [g.lower() for g in a["grain"]] for c in anchor) and \
            {g.lower() for g in a["grain"]} - set(anchor) <= {c.lower() for c in a["partition_columns"]}
        html = Path(a["dir"]) / "asset_manual.html"
        link = ""
        if html.exists() and object_dir:
            try:
                link = os.path.relpath(html, object_dir).replace(os.sep, "/")
            except ValueError:
                link = str(html)
        out.append({"asset": a["name"], "role": str(s.get("role") or ""), "note": str(s.get("note") or ""),
                    "grain": str(s.get("grain") or ""),
                    "anchor": anchor, "anchor_unique": unique, "grain_columns": ", ".join(a["grain"]),
                    "partition_columns": list(a["partition_columns"]),
                    "time_basis": _short_time(a["time_basis"]), "manual_status": a["status"],
                    "manual_html": link, "feeds": feeds.get(a["name"], {"object": [], "properties": 0, "parts": [], "relations": [], "actions": []}),
                    "node": w["node"], "node_role": w["node_role"], "attach_key": list(w["attach_key"]),
                    "same_as": twins.get(a["name"], []), "same_grain_as": twins.get(a["name"] + "#grain", [])})
    return out


def _node_names(model: dict) -> set:
    """模型里的逻辑节点名：对象名 + 组成部分名 + 关系指向的对端名。"""
    names = [_obj(model.get("object")).get("name")] + [p.get("name") for p in _items(model, "parts")] + \
            [r.get("to") for r in _items(model, "relations")]
    return {str(n).strip() for n in names if n and str(n).strip()}


def asset_nodes(model: dict) -> dict:
    """每张表挂在哪个逻辑节点下面：{资产名: {node, node_given, node_role, attach_key, primary}}。

    模型在 sources 里写了 node 的按它（写得不落地的不算，check 会提醒）；没写就按模型里的引用算：组成部分的数据源挂在那个
    组成部分上、主数据源挂在对象上、作为关联键对端的表挂在对端节点上；哪儿都没挂的表归对象节点——每张输入的表都要在图上看得见。
    """
    obj = _obj(model.get("object"))
    obj_name, names, primary = str(obj.get("name") or "").strip(), _node_names(model), {}
    for p in _items(model, "parts"):
        if p.get("source"):
            primary.setdefault(str(p["source"]).strip(), str(p.get("name") or "").strip())
    if obj.get("source"):
        primary.setdefault(str(obj["source"]).strip(), obj_name)
    for r in _items(model, "relations"):
        for k in _items(r, "keys"):
            t = _obj(k.get("to"))
            if t.get("asset") and str(r.get("to") or "").strip() in names:
                primary.setdefault(str(t["asset"]).strip(), str(r.get("to")).strip())
    out = {}
    for s in _items(model, "sources"):
        asset = str(s.get("asset") or "").strip()
        if not asset:
            continue
        given = str(s.get("node") or "").strip()
        node = given if given in names else primary.get(asset, obj_name)
        out[asset] = {"node": node, "node_given": given, "primary": primary.get(asset, ""),
                      "node_role": str(s.get("node_role") or "").strip() or ("主表" if primary.get(asset) == node and node != obj_name else ""),
                      "attach_key": [str(k).strip() for k in (s.get("attach_key") or []) if str(k).strip()]}
    return out


def _twins(facts: dict) -> dict:
    """疑似重复的表：粒度键相同的互为对照（same_grain）；行数也相同的（same_as）。键是资产名。"""
    out = {}
    for g in facts.get("same_grain") or []:
        names = [x["asset"] for x in g["assets"]]
        for x in g["assets"]:
            out.setdefault(x["asset"] + "#grain", []).extend(n for n in names if n != x["asset"])
            if x.get("rows") is not None:
                out.setdefault(x["asset"], []).extend(n for n, y in zip(names, g["assets"])
                                                     if n != x["asset"] and y.get("rows") == x["rows"])
    return out


def _short_time(t: str) -> str:
    """时间口径的短说法：取第一个分句（按日快照 / 当前态 …）。"""
    for sep in ("（", "，", "；"):
        t = t.split(sep)[0]
    return t.strip()


def _feeds(model: dict) -> dict:
    """每张表映射到模型的哪些部分——由模型各处的引用算出，不手写。"""
    out = {}
    obj = _obj(model.get("object"))
    for a in [x.get("asset") for _gn, its in _property_groups(model) for it in its for x in [_obj(it.get("source"))]] + \
             [x.get("asset") for p in _items(model, "parts") for it in _items_like(p.get("properties")) for x in [_obj(it.get("source"))]] + \
             [p.get("source") for p in _items(model, "parts")] + \
             [x.get("asset") for r in _items(model, "relations") for k in _items(r, "keys") for x in (_obj(k.get("from")), _obj(k.get("to")))] + \
             [x.get("asset") for a_ in _items(model, "actions") for x in _items(a_, "recorded_in")]:
        if a:
            out.setdefault(a, {"object": [], "properties": 0, "parts": [], "relations": [], "actions": []})
    for name in out:
        out[name] = {"object": ["定义", "状态", "分类"] if name == obj.get("source") else [],
                     "properties": sum(1 for _gn, its in _property_groups(model) for it in its
                                       if _obj(it.get("source")).get("asset") == name),
                     "parts": [p.get("name") for p in _items(model, "parts") if p.get("source") == name],
                     "relations": [r.get("name") for r in _items(model, "relations")
                                   if any(_obj(k.get("from")).get("asset") == name or _obj(k.get("to")).get("asset") == name
                                          for k in _items(r, "keys"))],
                     "actions": [x.get("name") for x in _items(model, "actions")
                                 if any(_obj(rec).get("asset") == name for rec in _items(x, "recorded_in"))]}
    return out


def materialize(model: dict, facts: dict, evidence: dict = None, object_dir="") -> dict:
    """模型的全量结构化内容：模型写的部分 + 工具算的验证状态、数据映射、检查记录、提醒。"""
    model = model if isinstance(model, dict) else {}
    cmap = check_map(evidence or {})
    result = check_model(model, facts, evidence)
    out = json.loads(json.dumps(model, ensure_ascii=False)) if isinstance(model, dict) else {}
    for r in _items(out, "relations"):
        r["cited"] = cited_ids(r.get("evidence"))
        r["verification"] = _verification(r, cmap, any(k.get("reliable") is False for k in _items(r, "keys")))
    for a in _items(out, "actions"):
        a["cited"] = cited_ids(a.get("evidence"))
    for o in _items(out, "object"):
        o["cited"] = cited_ids(o.get("evidence"))
    out["sources"] = enrich_sources(model, facts, object_dir)
    ev = evidence or {}
    out["checks"] = [{"id": c["id"], "kind": c.get("kind", ""), "assets": c.get("assets", []),
                      "purpose": c.get("purpose", ""), "claim": c.get("claim", ""), "holds": c.get("holds"),
                      "sql": c.get("sql", ""), "scope": c.get("scope", ""),
                      "result": ", ".join(f"{k}={v}" for k, v in zip(c.get("columns") or [], (c.get("rows") or [[""]])[0]))}
                     for c in ev.get("checks") or []]
    out["profile"] = ev.get("profile")
    out["key"] = result["key"]
    out["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    out["status"] = result["status"]
    out["reminders"] = {"gaps": result["gaps"], "reminders": result["reminders"]}   # notes 是模型写的说明，别占这个名字
    return out


def drill_payload(facts: dict) -> dict:
    """网页视图下钻用的东西：各表的族与列（取自各表的资产说明书）。"""
    out = {}
    for a in facts["assets"]:
        cols = {c["id"]: c for c in a["columns"]}
        out[a["name"]] = {"status": a["status"], "row": a["one_sentence"], "subject": a.get("subject", ""),
                          "grain": list(a.get("grain") or []), "pk": list(a.get("pk") or []),
                          "partition_columns": list(a.get("partition_columns") or []), "rows": a.get("rows"),
                          "table": a.get("table", ""), "families": [
            {"id": g["id"], "name": g["name"], "role": g["role"], "meaning": g["meaning"],
             "columns": [c for i in g["fields"] for c in [next((x for x in a["columns"] if x["name"] == i), None)] if c]}
            for g in a["groups"]]}
    return out


def _node_cell(s: dict) -> str:
    """数据映射表里"挂在哪个节点"的那一截：不是节点主表的表才写。"""
    role, keys = s.get("node_role") or "", ", ".join(s.get("attach_key") or [])
    if not role or role == "主表" or s.get("role") == "主数据源":
        return ""
    return f"<br>节点「{s.get('node') or '—'}」的{_cell(role)}" + (f"，按 `{_cell(keys)}` 挂" if keys else "")


def _src(s) -> str:
    s = _obj(s)
    return f"{s.get('asset', '')}.`{s.get('column', '')}`" if s.get("asset") else "—"


def _ev(item: dict, limit: int = 3) -> str:
    items = _strs(item.get("evidence"))
    return "；".join(items[:limit]) + ("…" if len(items) > limit else "")


def _prop_table(items: list) -> list:
    """属性表的几行：属性 | 取自 | 口径 | 别处的副本。"""
    rows = ["| 属性 | 取自 | 口径 | 别处的副本 |", "|---|---|---|---|"]
    for it in _items_like(items):
        copies = "；".join(f"{_obj(c).get('asset', '')}：{_obj(c).get('note', '')}" for c in (it.get("copies") or []) if isinstance(c, dict))
        caliber = it.get("measure") if isinstance(it.get("measure"), str) else ""
        if it.get("values"):
            caliber = (caliber + "｜" if caliber else "") + "取值：" + "、".join(map(str, it["values"]))
        rows.append("| " + " | ".join([_cell(it.get("name", "")), _cell(_src(it.get("source"))), _cell(caliber), _cell(copies or "无")]) + " |")
    return rows


def render_model(model: dict, facts: dict, evidence: dict = None, object_dir="", round_no: int = 1) -> str:
    """对象语义模型，Markdown。与 object_model.json 同源。永远能出（model 是对象即可）。"""
    full = materialize(model, facts, evidence, object_dir)
    model = model if isinstance(model, dict) else {}
    cmap = check_map(evidence or {})
    assets = [a["name"] for a in facts["assets"]]
    obj = _obj(model.get("object"))
    gaps, reminders = full["reminders"]["gaps"], full["reminders"]["reminders"]
    unchecked = check_model(model, facts, evidence)["unchecked"]
    key = full["key"]
    state = "已验证" if full["status"] == "verified" else "草稿"
    reasons = []
    if gaps:
        reasons.append(f"缺口 {len(gaps)} 条")
    if unchecked:
        reasons.append(f"关系未验证 {len(unchecked)} 条")
    if key["column"] and key["in_grain"] is not True:
        reasons.append("对象标识不在主数据源的粒度键里")
    elif key["in_grain"] is True and key["source_status"] != "verified":
        reasons.append("主数据源的说明书未到已验证")
    why = "" if state == "已验证" else "（" + "；".join(reasons) + "）"
    note = (f"提醒 {len(gaps) + len(reminders)} 条：缺口 {len(gaps)}｜提醒 {len(reminders)}" if (gaps or reminders) else "没有提醒")
    keyd = _obj(obj.get("key"))
    L = [f"# 对象语义模型：{obj.get('name') or '（未写）'}", "",
         f"> 状态：**{state}**{why}｜第 {round_no} 轮｜生成时间 {full['generated_at'][:16]}｜{note}", "",
         f"输入的表：{'、'.join(assets)}｜主数据源：{obj.get('source') or '未写'}", ""]
    if gaps or reminders:
        L.append("## 提醒")
        if gaps:
            L += [f"### 缺口 {len(gaps)} 条（改了才能到已验证）"]
            L += [f"- {_cell(g['where'])}：{_cell(_short(g['message']))}" for g in gaps]
        if reminders:
            L += ["", f"### 提醒 {len(reminders)} 条（不影响出稿）"]
            L += [f"- {_cell(r['where'])}：{_cell(_short(r['message']))}" for r in reminders]
        L.append("")
    L += ["## 定义", str(obj.get("definition") or "未写"), "",
          f"- 标识：`{keyd.get('column') or '未写'}`" + (f"（{keyd.get('name')}）" if keyd.get("name") else "")
          + f"｜粒度：{obj.get('grain') or '未写'}｜时间口径：{obj.get('time_basis') or '未写'}",
          f"- 数量：{_n(obj.get('count')) if obj.get('count') is not None else '未写'}"
          f"｜主数据源：{obj.get('source') or '未写'}" + (f"（说明书：{key['source_status']}）" if key["source_status"] else ""),
          f"- 确认程度：{_c(obj, cmap)}｜依据：{_ev(obj) or '—'}", ""]
    idn = _items(model, "object.identity_in")
    if idn:
        L += ["### 在各张表里的标识", "| 表 | 列 | 一个对象一行 | 说明 |", "|---|---|---|---|"]
        L += [f"| {x.get('asset', '')} | `{_cell(', '.join(map(str, x.get('columns') or [])))}` | "
              f"{'是' if x.get('unique') else '否'} | {_cell(x.get('how'))} |" for x in idn]
        L.append("")
    for x in _items(model, "object.state"):
        L += [f"### 状态：{x.get('name', '')}",
              f"- 取值列：{_src({'asset': x.get('asset'), 'column': x.get('column')})}"
              + (f"（代码列 `{x.get('code_column')}`）" if x.get("code_column") else ""),
              f"- 流转：{_cell(x.get('flow') or '未写')}｜取值：{'、'.join(map(str, x.get('values') or []))}",
              f"- 说明：{_cell(x.get('note') or '—')}｜确认程度：{_c(x, cmap)}｜依据：{_ev(x) or '—'}", ""]
    cls = _items(model, "object.classifications")
    if cls:
        L += ["### 分类", "| 分类 | 依据列 | 取值与数量 |", "|---|---|---|"]
        for x in cls:
            by = _obj(x.get("by"))
            vals = "、".join(str(v.get("value")) + (f" {v.get('count')}" if isinstance(v, dict) and v.get("count") is not None else "")
                            for v in (x.get("values") or []) if isinstance(v, dict))
            L.append(f"| {_cell(x.get('name', ''))} | {_cell(_src(by))} | {_cell(vals)} |")
        L.append("")

    L += ["## 属性"]
    pgroups = _property_groups(model)
    for gname, its in pgroups:
        L += [f"### {_cell(gname)}"] + _prop_table(its) + [""]
    if not pgroups:
        L += ["- 无", ""]

    L += ["## 组成部分"]
    for p in _items(model, "parts"):
        L += [f"### {p.get('name', '')}（{_cell(p.get('kind') or '')}｜{_cell(p.get('cardinality') or '')}）",
              f"- 数据源：{p.get('source', '')}｜粒度：{_cell(p.get('grain') or '')}｜每个对象：{_cell(p.get('per_object') or '')}",
              f"- 部分自己的键：`{_cell(', '.join(map(str, p.get('key') or [])))}`｜挂在对象上用的键："
              f"`{_cell(', '.join(map(str, p.get('attach_key') or [])))}`",
              f"- 确认程度：{_c(p, cmap)}｜依据：{_ev(p) or '—'}", ""]
        L += _prop_table(_items_like(p.get("properties"))) + [""]
        for c in _items(p, "carried_copies"):
            L += [f"- 表里另带的副本：{c.get('asset', '')} 的 `{_cell(', '.join(map(str, c.get('columns') or [])))}`：{_cell(c.get('note'))}"]
        L.append("")
    if not _items(model, "parts"):
        L += ["- 无", ""]

    L += ["## 关系"]
    for r in _items(full, "relations"):               # 用补全后的：带着工具算的验证状态与引用的检查编号
        m = _obj(r.get("multiplicity"))
        v = VERIFICATION_LABELS[r.get("verification") or "static"]
        L += [f"### {_cell(r.get('kind') or '未写类型')}｜{r.get('name') or '（未命名）'}",
              f"{r.get('from') or ''} **{m.get('from', '')}** ── **{m.get('to', '')}** {r.get('to') or ''}", "",
              "| 关联键 | 状态 | 说明 |", "|---|---|---|"]
        for k in _items(r, "keys"):
            t = _obj(k.get("to"))
            ks = _cell(_src(k.get("from"))) + (f" → {_cell(_src(t))}" if t.get("asset") else "")
            L.append(f"| {ks} | {'失效' if k.get('reliable') is False else '有效'} | {_cell(k.get('issue') or k.get('note') or '')} |")
        cited = r.get("cited") or []
        L += ["", f"- 验证：**{v}**" + (f"（{'、'.join(cited)}）" if cited else ""),
              f"- 依据：{'；'.join(_strs(r.get('evidence'))) or '—'}"]
        for ref, verb in ((r.get("produced_by"), "产生"), (r.get("changed_by"), "改变")):
            if ref:
                L.append(f"- 由动作「{ref}」{verb}")
        if _obj(r.get("target")).get("known") is False:
            L.append(f"- 对端没有数据源：{_cell(_obj(r.get('target')).get('note'))}")
        L += [f"- {_cell(x)}" for x in _strs(r.get("notes"))]
        L.append("")
    if not _items(model, "relations"):
        L += ["- 无", ""]

    L += ["## 动作"]
    for a in _items(full, "actions"):
        rec = "；".join(f"{_obj(x).get('asset', '')} 的 " + "、".join(f"`{c}`" for c in (_obj(x).get("columns") or []))
                       for x in _items(a, "recorded_in"))
        L += [f"### {a.get('name') or '（未命名）'}（作用于 {a.get('acts_on') or ''}）",
              f"- 效果：{_cell(a.get('effect') or '')}｜依据：{_cell(a.get('basis') or '')}",
              f"- 记录在：{rec or '没有记录'}｜确认程度：{_c(a, cmap)}｜依据：{_ev(a) or '—'}"]
        L += [f"- {_cell(x)}" for x in _strs(a.get("notes"))]
        L.append("")
    if not _items(model, "actions"):
        L += ["- 无", ""]

    L += ["## 数据映射", "| 表 | 角色 | 对象标识列 | 唯一 | 一行是什么 | 粒度键 | 时间口径 | 说明书 |", "|---|---|---|---|---|---|---|---|"]
    L += [f"| {s['asset']} | {_cell(s['role'] or '—')}{_node_cell(s)} | `{_cell(', '.join(s['anchor']))}` | {'是' if s['anchor_unique'] else '否'} | "
          f"{_cell(s['grain'])}｜{_cell(s['grain_columns'])}｜{_cell(s['time_basis'])} | {s['manual_status'] or '—'} |"
          for s in full["sources"]]
    L += ["", "## 一致性问题"]
    for i in _items(model, "issues"):
        affects = "、".join(map(str, i.get("affects") or []))
        L.append(f"- **{_cell(i.get('kind') or '问题')}**：{_cell(i.get('text'))}"
                 + (f"（影响：{_cell(affects)}）" if affects else "")
                 + (f"｜依据：{_cell(_ev(i, 2))}" if _strs(i.get("evidence")) else ""))
    if not _items(model, "issues"):
        L += ["- 无"]
    checks = full["checks"]
    held = sum(1 for c in checks if c["holds"] is True)
    failed = sum(1 for c in checks if c["holds"] is False)
    L += ["", "## 依据与数据检查"]
    if key["column"]:
        L.append(f"- 对象标识：`{key['column']}`" + ("在" if key["in_grain"] else "不在") + "主数据源的粒度键里"
                 + ("，已随那张表的说明书验证" if key["source_status"] == "verified" else "，但主数据源的说明书还没到已验证"))
    prof = (full.get("profile") or {}).get("rows") or []
    L.append(f"- 关联列画像：{len(prof)} 行" if prof else "- 关联列画像：还没记录")
    L.append(f"- 检查 {len(checks)} 笔" + (f"：成立 {held}｜不成立 {failed}｜其余只留证或判不了" if checks else ""))
    for c in checks:
        verdict = {True: "成立", False: "不成立", None: "只留证，不判" if not c["claim"] else "判不了"}[c["holds"]]
        L.append(f"- {c['id']} {_cell(c['kind'])}" + (f"（{'、'.join(c['assets'])}）" if c["assets"] else "")
                 + f"：{c['purpose'] or '—'}" + (f"｜主张 `{_cell(c['claim'])}`" if c["claim"] else "") + f" → {verdict}")
    if not checks and not prof:
        L.append("- 尚未记录任何数据检查：以上内容全部只有静态证据")
    L += ["", "## 说明"] + ([f"- {_cell(x)}" for x in _strs(model.get("notes"))] or ["- 无"]) + [""]
    return "\n".join(L)


# ═══════════════════════════════════════════════════════════════
# 网页视图（给人看的；与 Markdown、json 同一份内容）
# ═══════════════════════════════════════════════════════════════

def render_html(full: dict, facts: dict, template: str = "") -> str:
    """object_model.html：模型 + 各表的族与列（下钻用）塞进自带数据的页面。模板里只有一个 __PAYLOAD__ 槽。"""
    tpl = template or _TEMPLATE.read_text(encoding="utf-8")
    payload = json.dumps({"model": full, "assets": drill_payload(facts)}, ensure_ascii=False).replace("</", "<\\/")
    return tpl.replace("__PAYLOAD__", payload)
