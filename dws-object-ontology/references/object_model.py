#!/usr/bin/env python3
"""object_model —— 对象语义模型（网）的结构化内容（model.json）：结构说明、骨架、合并、提醒、渲染。

模型由模型一块一块写：每个对象一块（定义、主表、键、成员表、指进来的指向），外加动作、问题、说明。
网是推出来的——工具按"哪张表的哪一列装的是哪个对象的标识"推出边（只到主表）、直连（同一个对象的任意两组键）、
悬空（没有主表的对象）。工具做四件事，而且前三件同出一个结构定义（SPEC）——说明文档、骨架、形状检查不会对不上：
    model_schema_doc()          结构说明 + 怎么记检查（`--stage schema` 打给模型看）
    model_skeleton(facts)        骨架：只预填显而易见的对象块与指向，省得手敲括号
    put_block(model, block)      把一块合并进网（同名对象替换，其余追加；动作 / 问题 / 说明整体替换）
    check_model(m, facts, ev)    提醒（不拦）：只守两条底线，其余只提醒
    materialize / render_html                 渲染（json 是唯一交付物，网页从它渲染；不出 Markdown）

两条底线（与资产级同一条规矩）：
    每张表都有归属，且依据是校验过的   输入的每张表都要恰好归进一个对象的 members；名字引用要能落地——表名、列名、
                                      对象名、动作名都要真存在；主表的键要在它的粒度键里；每张表的说明书都已验证
    查没查数据要如实                 对象升到「已验证」要求：主表的说明书已验证（对象标识在主表里唯一，沿用那张表的
                                      粒度键检查），且指进来的每个指向都有一笔有结论的指向检查（成立，或阈值内，或标了失效）
其余一律是提醒。模型随时能出，缺口和提醒写在抬头。对象与动作用名字互相引用，不设编号；不存取数路径。
指向的「验证通过 / 含告警 / 未通过 / 未验证」由工具按指向检查的结果算，模型不写。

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

MODEL_SCHEMA_VERSION = "2.2"

CONFIRMATIONS = ("static", "data")
CONFIRMATION_LABELS = {"static": "从资产说明书里的事实得出", "data": "数据验证过"}
CONF_DOC = ("确认程度：static（从各表说明书里的事实得出）或 data（数据验证过，evidence 里要引用检查编号，"
            "如 O003；成立或不成立都算）；不写按 static")
VERIFICATION_LABELS = {"data": "验证通过", "data_ok": "验证通过（阈值内）", "data_warn": "含告警（真有问题、已交代）",
                       "refuted": "验证未通过", "static": "未做数据验证", "unchecked": "未验证",
                       "weak": "弱验证（没有主表，和别的指向对得上）", "weak_warn": "弱验证没过"}
VERIFIED_STATES = ("data", "data_ok")
RULE_DOC = ("**怎么取数**：指向同一个对象的任意两组键可以直接相等 join，不必经过主表（少一张表，孤儿行也不丢）；"
            "要用到对象的属性或靠它过滤时再经过主表。画出来的边只到主表——同一个对象的表之间不直接连线。")

# ── 结构的唯一出处：说明文档、骨架、形状检查都从这里生成 ──
# (路径, 类型, 必填, 说明)   类型：str / str[] / str|null / obj / obj[] / num
TOP_SPEC = [
    ("schema_version", "str", True, f'固定写 "{MODEL_SCHEMA_VERSION}"'),
    ("objects", "obj[]", True, "对象（网上的圈）：每个对象一块，一块一块写、一块一块合并（`--stage put --file 块.json`）"),
    ("actions", "obj[]", True, "动作：对象身上会发生的事，以及记录在哪"),
    ("issues", "obj[]", True, "一致性问题：数据检查发现的、数据与模型对不上的地方，没有就留空数组"),
    ("relations", "obj[]", False, "对象之间的关系：有指向的每一对对象起一个名字（不超过 4 个字），全网图边上的标签就是它"),
    ("notes", "str[]", False, "说明：怎么读这份模型"),
]
OBJECT_SPEC = [
    ("name", "str", True, "对象名：这一圈表共同描述的那个对象（业务叫法）"),
    ("definition", "str", True, "定义：一句话说清这个对象是什么"),
    ("source", "str|null", True, "主表（老家）：一行一个对象、别的表指着它的那张表（填资产名）；网里没有它的主表就写 null"),
    ("key", "obj", True, "对象标识"),
    ("key.name", "str", False, "标识的业务名，如「机会点编号」"),
    ("key.column", "str", False, "标识列：在主表里唯一确定一个对象的列名（source 为 null 时可空）"),
    ("grain", "str", False, "一行是什么，如「每个机会点一行」"),
    ("state", "obj[]", False, "状态：阶段、结果这类会变的取值"),
    ("classifications", "obj[]", False, "分类：按某一列把对象分成几类"),
    ("time_basis", "str", False, "时间口径"),
    ("count", "num", False, "现有多少个（查过数据才填）"),
    ("members", "obj[]", True, "成员：归这个对象的表（主表也列进来）；一张表只归一个对象"),
    ("pointers", "obj[]", False, "指进来的指向：哪些表的哪一列装的是这个对象的标识、对到对象的哪一列——网的底料，边和直连都从它推出来"),
    ("properties", "obj[]", False, "属性，按组：对象自己有的东西"),
    ("evidence", "str[]", False, "依据：指向各表说明书里的事实；数据验证过的写检查编号（如 O003）"),
    ("confirmation", "str", False, CONF_DOC),
    ("notes", "str[]", False, "说明"),
]
ITEMS = {
    "state": "每项 name、asset、column（取值列）、code_column（代码列，可省）、values（取值）、"
             "flow（流转，用 → 写成一行，分叉用 |，如「进行中 → 已赢 | 已输」）、note、evidence、confirmation",
    "classifications": "每项 name、by（asset、column）、values（每项 value、count）、evidence、confirmation",
    "members": "每项 asset（资产名）、role（这张表在对象里是什么：主表 / 明细 / 观察记录 / 同一对象的另一份数据 …随手写）、note",
    "pointers": "每项 asset、column（哪张表的哪一列）、to（指到对象的哪一列：有主表就是主表里装这个对象标识的列，"
                "如 opp_id；没有主表就写逻辑列名，如 emp_id。不写按对象块的 key.column——绝大多数表在库里没有主键，"
                "这一列由你按说明书和跨表事实来定，不要指望库里的主键）、role（角色名：这列在这张表里叫什么，如 所属机会点 / 审批人 / 客户经理——"
                "取数时按它挑键）、reliable（false = 这组键不能用于取数，要在 issue 里写一句原因）、issue、evidence、notes。"
                "指向同一对象的多组列都记进来（一张表对一个对象只有一条边，边里带几组键）",
    "properties": "每项 name（组名）、items（每项 name、source（asset、family 族的编号、column）、measure（度量的口径）、"
                  "values、copies（别处的副本：asset、family、note）、evidence、confirmation）",
    "actions": "每项 name（别处靠名字引用它）、acts_on（作用于谁：对象名或表名）、effect（带来什么改变）、"
               "recorded_in（记录在哪：每项 asset、columns）、basis（依据：事件记录 / 状态快照 / 数据推断，随手写）、"
               "evidence、confirmation、notes",
    "issues": "每项 kind、text、affects（影响到哪些对象、动作或表，填名字）、evidence",
    "relations": "每项 from（存着对方标识的那一方，对象名）、to（被指的对象名）、name（这层关系叫什么：不超过 4 个字，如 归属 / 申请 / 转化 / 负责）。"
                 "哪几对对象、各自有哪几条指向，工具按模型里的指向起草（骨架和 check 都会列出来），你只管起名",
}
RELATION_NAME_MAX = 4
_TYPE_LABEL = {"str": "字符串", "str[]": "字符串数组", "str|null": "字符串或 null", "obj": "对象", "obj[]": "对象数组", "num": "数字"}
_TEMPLATE = Path(__file__).resolve().parent / "templates" / "object_model_view.html"


# ═══════════════════════════════════════════════════════════════
# 结构说明与骨架（都从 SPEC 生成）
# ═══════════════════════════════════════════════════════════════

def _cell(text) -> str:
    return str(text if text is not None else "").replace("|", "｜").replace("\n", " ")


def model_schema_doc() -> str:
    L = [f"# 对象语义模型（网）结构（schema {MODEL_SCHEMA_VERSION}）", "",
         "各表的资产说明书 → 一张对象语义模型（网）。节点是表，边是表和表之间经验证的连接，对象是一圈表 + 定义。"
         "JSON 对象，由你一块一块写：`prepare` 落的 `model_skeleton.json` 里预填了显而易见的对象块，把一块复制出来改好，"
         "`--stage put --file 块.json` 合并进网（块是 `{\"object\": {…}}`；动作、问题、说明是另一块 "
         "`{\"actions\": […], \"issues\": […], \"notes\": […]}`）。", "",
         "**你写的只有四样**：对象块（定义、主表、键、成员表）、指进来的指向（哪张表的哪一列装的是这个对象的标识、对到哪一列、角色名）、"
         "对象之间的关系名（有指向的每一对对象起一个不超过 4 个字的名字）、动作与问题。边只到主表、同一个对象的两组键可以直接 join、"
         "哪几对对象有关系——都是工具从指向推出来的，不用你画。", "",
         "**对象与动作用名字互相引用，不设编号；不存取数路径**。", "",
         "| 字段 | 必填 | 写什么 |", "|---|---|---|"]
    for path, kind, req, doc in TOP_SPEC:
        L.append(f"| `{path}` | {'是' if req else '否'} | {_cell(doc)} |")
    for path, kind, req, doc in OBJECT_SPEC:
        L.append(f"| `objects[].{path}` | {'是' if req else '否'} | {_cell(doc + ('。' + ITEMS[path] if path in ITEMS else ''))} |")
    L += ["", "## 对象怎么划", "",
          "- 先找锚：老家 = 粒度键去掉分区列后只剩一列的表，那一列是一个身份的键（概要里的老家表）。被别的表指着的锚多半是一个对象。",
          "- 再归表：每张表问一句「它的行离开哪个身份就没意义」——离开机会点就没意义的（方案、预测、审批产品）归机会点的 members；"
          "自己有身份、被多个对象引用的（客户、产品）独立成对象；粒度键和某张老家表相同的，多半是同一对象的另一份数据。",
          "- 后起名：对象名用业务叫法，定义、状态、分类照各表说明书里的事实写。一张表只归一个对象；圈画大画小不影响边。",
          "- 没有主表的对象（网里只有指向它的列、没有以它为键的表——比如员工、组织这种没做过资产分析的维度）：照样建对象，"
          "`source` 写 null、`key.column` 可空，把指向它的列记进 pointers（to 写逻辑列名）。网里它是一个虚节点：指着它的表都连到它上面；"
          "它有两组以上指向时工具起草两两对照的弱验证（这些列装的是不是同一批标识）。", "",
          "## 指向怎么写", "",
          "- 指向记在**被指向的对象**里：`DWB_OPP_PLAN_D.opp_id` 指向机会点，就写在机会点块的 pointers 里（to 写机会点主表里的 opp_id）。"
          "指向同一对象的表各自一条边到主表。",
          "- to 是「对到对象的哪一列」：绝大多数表在库里没有主键，别指望它——按各表说明书里的粒度键分析、跨表事实里的同名列 / 血缘同源来定；"
          "不同表可能指到对象的不同列（有的存编号、有的存代码），所以 to 记在每条指向上，不写在对象上。",
          "- 一张表里有好几列指向同一个对象（创建人 / 审批人 / 客户经理都指向员工）：都记进来，各带角色名——边只有一条，键有几组。",
          "- 角色名取那列的中文名（资产说明书里写好的），不合适就改；取数时按角色名挑键。",
          "- 同名不同义的列（机会点的 manager_id 和客户的 manager_id）不要硬凑成一个对象：各建各的，或者只记一个、另一个写进 issues。",
          "- 对象之间的关系名（`relations`）：工具按指向列出哪几对对象有关系、各自的角色是什么（骨架、`--stage check` 都有），"
          "你只给每一对起一个不超过 4 个字的名字——归属 / 申请 / 转化 / 负责 / 位于。全网图的边上写它。", "",
          "## 工具只守两条底线，其余只提醒（不拦出稿）", "",
          "1. **每张表都有归属，且依据是校验过的**：输入的每张表都要恰好归进一个对象的 `members`；每张表的资产说明书都要已验证"
          "（校验过才能作为依据，不然对象级又得自己跑一遍）；名字引用要能落地——表名、列名、对象名、动作名都要真存在，"
          "对象名不能重，一列只能指向一个对象；主表的键要在主表的粒度键里。做不到是缺口，`--stage check` 会全量列出。",
          "2. **查没查数据要如实**：对象升到「已验证」要求主表的资产说明书已验证，且指进来的每个指向都有一笔有结论的指向检查"
          "（全部匹配成立；或阈值内；或数据没对上但标了 `reliable: false` 并写了原因）。指向检查的 SQL 由 `--stage check` 按你写的"
          "指向起草（一个对象一条语句，每组指向一行），执行、存结果、`--stage log-profile` 记下即可，不用在依据里引用编号。"
          "写了 `data` 的其它信息（定义、状态、动作）要在 evidence 里引用一笔有结论的检查。", "",
          "其余都只是提醒，不影响出稿：成员表没直接连到主表、关系列还没归指向、没写依据、没写基数。模型照样出，提醒写在抬头。", "",
          RULE_DOC, "", CLAIM_DOC]
    return "\n".join(L) + "\n"


def model_skeleton(facts: dict) -> dict:
    """骨架：只预填显而易见的对象块与指向（同名、而且全库只有这一个老家）；其余结构留空。不含任何需要模型反复改的判断。"""
    sk = {"schema_version": MODEL_SCHEMA_VERSION}
    for path, kind, _req, _doc in TOP_SPEC[1:]:
        sk[path] = {"obj[]": [], "str[]": []}[kind]
    assets = {a["name"]: a for a in facts["assets"]}
    for h in facts.get("hubs") or []:
        cands = [c for c in h["candidates"] if c["prefill"]]
        if not cands:
            continue                      # 没有别的表指着它的老家：多半是某个对象的组成部分，归表时再定
        a = assets[h["asset"]]
        o = {"name": h["subject"] or h["asset"], "definition": h["one_sentence"] or "", "source": h["asset"],
             "key": {"name": h["comment"] or h["column"], "column": h["column"]},
             "grain": f"每个{h['subject'] or h['asset']}一行" if h["subject"] else "",
             "state": [], "classifications": [], "time_basis": a["time_basis"], "count": h.get("rows"),
             "members": [{"asset": h["asset"], "role": "主表", "note": ""}],
             "pointers": [{"asset": c["asset"], "column": c["column"], "to": h["column"], "role": c["comment"] or c["column"],
                           "reliable": True, "issue": "", "evidence": list(c["evidence"].values()), "notes": []}
                          for c in cands],
             "properties": [], "evidence": [f"{h['asset']} 的资产说明书：主体「{h['subject']}」，粒度键 {', '.join(h['grain'])}"
                                            f"（{h['status'] or '草稿'}）；候选指向见跨表事实"],
             "confirmation": "static", "notes": []}
        sk["objects"].append(o)
    sk["relations"] = [{k: r[k] for k in ("from", "to")} | {"name": ""} for r in build_network(sk, facts)["relations"]]
    return sk


def load_model(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save_model(model: dict, path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def empty_model() -> dict:
    m = {"schema_version": MODEL_SCHEMA_VERSION}
    for path, kind, _req, _doc in TOP_SPEC[1:]:
        m[path] = {"obj[]": [], "str[]": []}[kind]
    return m


def put_block(model: dict, block) -> tuple:
    """把模型写的一块合并进网。

    块是 {"object": {…}}（一块对象）或 {"objects": […]}（几块）；同名对象替换、其余追加，顺序照模型给的来。
    块里有 actions / issues / notes 的，整体替换对应那部分。返回 (合并后的模型, 说明文字)。
    """
    model = dict(model if isinstance(model, dict) else empty_model())
    for path, kind, _req, _doc in TOP_SPEC[1:]:
        model.setdefault(path, {"obj[]": [], "str[]": []}[kind])
    model["schema_version"] = MODEL_SCHEMA_VERSION
    block = block if isinstance(block, dict) else {}
    objs = [_obj(o) for o in ([block["object"]] if _obj(block.get("object")) else _items(block, "objects"))]
    objs = [o for o in objs if str(o.get("name") or "").strip()]
    placed = []
    if objs:
        names = [str(o["name"]).strip() for o in objs]
        dup = sorted({n for n in names if names.count(n) > 1})
        if dup:
            raise ValueError(f"这一块里对象名重复：{'、'.join(dup)}")
        new_by_name, seen, merged = dict(zip(names, objs)), set(), []
        for o in _items(model, "objects"):                     # 同名的原地替换、位置不动；新加的排在后面
            n = str(o.get("name") or "").strip()
            merged.append(new_by_name[n] if n in new_by_name else o)
            seen.add(n)
        model["objects"] = merged + [o for n, o in zip(names, objs) if n not in seen]
        placed.append("对象 " + "、".join(names))
    for key in ("actions", "issues", "notes", "relations"):
        if key in block:
            model[key] = block[key] if isinstance(block[key], list) else []
            placed.append(f"{key} {len(model[key])} 条")
    if not placed:
        raise ValueError("这一块里没有可合并的内容：要 {\"object\": {…}} / {\"objects\": […]}，或带 actions / issues / relations / notes")
    return model, "；".join(placed)


# ═══════════════════════════════════════════════════════════════
# 小工具
# ═══════════════════════════════════════════════════════════════

def _obj(v) -> dict:
    return v if isinstance(v, dict) else {}


def _items(container, key: str) -> list:
    """对象数组：不是列表就当空，列表里不是对象的项跳过。"""
    v = container.get(key) if isinstance(container, dict) else None
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _items_like(v) -> list:
    """对象数组；写得再随便也尽量读：{"items": […]} 取 items，纯对象取它的值，其余当空。"""
    if isinstance(v, list):
        return [x for x in v if isinstance(x, dict)]
    if isinstance(v, dict):
        if isinstance(v.get("items"), list):
            return [x for x in v["items"] if isinstance(x, dict)]
        return [x for x in v.values() if isinstance(x, dict)]
    return []


def _strs(v) -> list:
    if v is None:
        return []
    if isinstance(v, str):
        return [v] if v.strip() else []
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v if x is not None and str(x).strip()]
    return [str(v)]


def _property_groups(o: dict) -> list:
    """对象的属性：按组（name + items）；写得扁平（直接列属性，没有分组）也认。返回 [(组名, [属性])]。"""
    groups, flat = [], []
    for g in _items(o, "properties"):
        if "items" in g or "group" in g:
            groups.append((str(g.get("name") or g.get("group") or ""), _items_like(g.get("items"))))
        else:
            flat.append(g)
    return groups + ([("未分组", flat)] if flat else [])


def _n(v) -> str:
    if v is None:
        return "未取到"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def objects_of(model: dict) -> list:
    return [o for o in _items(model, "objects") if str(o.get("name") or "").strip()]


def _lc(v) -> str:
    return str(v or "").strip().lower()


# ═══════════════════════════════════════════════════════════════
# 把网推出来：归属、指向、边、直连、悬空
# ═══════════════════════════════════════════════════════════════

def build_network(model: dict, facts: dict, evidence: dict = None) -> dict:
    """从模型推网。全是推导，不含判断：

    member_of   {资产名: [对象名…]}                 归属（正常只有一个）
    pointers    所有指向的扁平列表，带 object / to（对到对象的哪一列）/ verification
    by_object   {对象名: [指向…]}  out_of  {资产名: [指向…]}  holders {对象名: [资产名…]}
    edges       边：一张表对一个对象一条，只到主表，带几组键
    links       画网用的每一条连线：表 → 主表（kind home）或 表 → 没主表对象的虚节点（kind virtual）
    virtual     没主表、但有指向的对象 → 虚节点 [{id: "obj:名", …}]
    unassigned  关系列里没归指向、也不是自己身份的列 [(资产, 列)]
    """
    assets = {a["name"]: a for a in facts["assets"]}
    cols = {n: {_lc(c["name"]): c for c in a["columns"]} for n, a in assets.items()}
    rows, weak = {}, {}
    for r in ((evidence or {}).get("profile") or {}).get("rows") or []:
        if not isinstance(r, dict):
            continue
        k = (str(r.get("object") or ""), str(r.get("asset") or ""), _lc(r.get("column")))
        if r.get("kind") == "weak":                               # 弱验证：同一指向可能和好几列对照过，行都留着
            weak.setdefault(k, []).append(r)
        else:
            rows[k] = r
    objs = objects_of(model)
    names = [o["name"] for o in objs]
    member_of = {a: [] for a in assets}
    for o in objs:
        for m in _items(o, "members"):
            a = str(m.get("asset") or "").strip()
            if a in member_of and o["name"] not in member_of[a]:
                member_of[a].append(o["name"])
    pointers, seen = [], {}
    for o in objs:
        source, key = str(o.get("source") or "").strip(), _lc(_obj(o.get("key")).get("column"))
        for p in _items(o, "pointers"):
            asset, column = str(p.get("asset") or "").strip(), str(p.get("column") or "").strip()
            given = _lc(p.get("to"))
            row = rows.get((o["name"], asset, _lc(column)))
            wk = weak.get((o["name"], asset, _lc(column))) or []
            dup = seen.get((asset, _lc(column)))
            pointers.append({**p, "object": o["name"], "asset": asset, "column": column,
                             "role_shown": str(p.get("role") or "").strip() or (cols.get(asset, {}).get(_lc(column), {}).get("comment") or column),
                             "to": given or (key if source else ""), "to_given": bool(given), "home": source,
                             "verification": _pointer_state(p, row, dangling=not source, weak=wk),
                             "stats": {k: row.get(k) for k in ("row_cnt", "notnull_cnt", "distinct_cnt", "matched_cnt", "orphan_cnt", "match_rate", "sid")}
                             if row else None,
                             "weak": [{k: w.get(k) for k in ("partner", "both_cnt", "a_in_b_rate", "b_in_a_rate", "holds", "sid")} for w in wk],
                             "duplicate_of": dup, "member_of": member_of.get(asset, [])})
            seen.setdefault((asset, _lc(column)), o["name"])
    by_object, out_of, holders = {}, {}, {}
    for p in pointers:
        by_object.setdefault(p["object"], []).append(p)
        out_of.setdefault(p["asset"], []).append(p)
        holders.setdefault(p["object"], [])
        if p["asset"] not in holders[p["object"]]:
            holders[p["object"]].append(p["asset"])
    edges = {}
    for p in pointers:
        if not p["home"]:
            continue                                         # 没有主表的对象：悬空，不画边
        edges.setdefault((p["asset"], p["object"]), {"from": p["asset"], "to": p["home"], "object": p["object"], "keys": []})
        edges[(p["asset"], p["object"])]["keys"].append(p)
    edge_list = []
    for e in edges.values():
        states = [k["verification"] for k in e["keys"]]
        edge_list.append({**e, "verification": _combine(states),
                          "multiplicity": {"from": _side_multiplicity(e["from"], e["keys"], assets), "to": "1" if e["keys"][0]["home"] else "?"}})
    edge_list.sort(key=lambda e: (e["object"], e["from"]))
    rel = {}                                                   # 对象之间的关系：X 圈里的表存着 Y 的标识（X → Y）；自己圈内的指向不算
    for p in pointers:
        holder = (member_of.get(p["asset"]) or [""])[0]
        if not holder or holder == p["object"]:
            continue
        r = rel.setdefault((holder, p["object"]), {"from": holder, "to": p["object"], "pointers": [], "roles": []})
        r["pointers"].append(p)
        if p["role_shown"] and p["role_shown"] not in r["roles"]:
            r["roles"].append(p["role_shown"])
    names = {}
    for x in _items(model, "relations"):
        if _obj(x).get("from") and _obj(x).get("to"):
            names[(str(x["from"]).strip(), str(x["to"]).strip())] = str(x.get("name") or "").strip()
    relations = [{**r, "name": names.get(k, ""), "unnamed": not names.get(k), "count": len(r["pointers"]),
                  "verification": _combine([p["verification"] for p in r["pointers"]])} for k, r in sorted(rel.items())]
    relations.sort(key=lambda r: (r["from"], r["to"]))
    links = [{"from": p["asset"], "to": p["home"] or f"obj:{p['object']}", "object": p["object"],
              "kind": "home" if p["home"] else "virtual", "column": p["column"], "to_column": p["to"],
              "role": p["role_shown"], "verification": p["verification"], "reliable": p.get("reliable") is not False}
             for p in pointers]
    virtual = [{"id": f"obj:{o['name']}", "object": o["name"], "definition": str(o.get("definition") or ""),
                "holders": list(holders.get(o["name"], [])), "pointers": len(by_object.get(o["name"], [])),
                "weak": sum(1 for x in by_object.get(o["name"], []) if x["verification"] == "weak"),
                "weak_warn": sum(1 for x in by_object.get(o["name"], []) if x["verification"] == "weak_warn")}
               for o in objs if not str(o.get("source") or "").strip() and by_object.get(o["name"])]
    assigned = {(_lc(p["asset"]), _lc(p["column"])) for p in pointers}
    unassigned = []
    for a in facts["assets"]:
        core = {_lc(c) for c in a["grain_core"]}
        for c in a["columns"]:
            if c["role"] == "relation" and _lc(c["name"]) not in core and (a["name"].lower(), _lc(c["name"])) not in assigned:
                unassigned.append({"asset": a["name"], "column": c["name"], "comment": c["comment"]})
    return {"objects": objs, "names": [o["name"] for o in objs], "member_of": member_of, "pointers": pointers, "by_object": by_object,
            "out_of": out_of, "holders": holders, "edges": edge_list, "links": links, "virtual": virtual, "unassigned": unassigned,
            "relations": relations, "relation_names": names}


def _pointer_state(p: dict, row: dict, dangling: bool = False, weak: list = None) -> str:
    """指向的验证状态由工具算：按指向检查里那一行算。没有主表的对象做不了指向检查：有和别的指向两两对照的弱验证结果就按它算
    （weak 对得上 / weak_warn 对不上），没有就是未做数据验证（static）。"""
    unreliable = p.get("reliable") is False
    explained = unreliable and bool(str(p.get("issue") or "").strip())
    if dangling:
        if any(w.get("holds") is False for w in weak or []):
            return "weak_warn"
        return "weak" if any(w.get("holds") is True for w in weak or []) else "static"
    if not row:
        return "static" if explained else "unchecked"
    if explained:                                    # 真有问题、已标失效并写了原因：含告警
        return "data_warn"
    if row.get("identity") is True:                  # 每个值都在主表里找到：通过
        return "data"
    if row.get("holds") is True:                     # 有找不到的，但落在阈值内（模型带阈值记的）：通过（阈值内），不是告警
        return "data_ok"
    return "refuted"


def _combine(states: list) -> str:
    """一条边（几组键）的验证状态：有一组没验证就没验证；有一组没对上就没对上；都过了，有告警就是含告警。"""
    if not states:
        return "unchecked"
    if any(s == "unchecked" for s in states):
        return "unchecked"
    if any(s == "weak_warn" for s in states):
        return "weak_warn"
    if any(s == "data_warn" for s in states):
        return "data_warn"
    if any(s == "data_ok" for s in states):
        return "data_ok"
    if any(s == "refuted" for s in states):
        return "refuted"
    if any(s == "static" for s in states):
        return "data_warn"
    return "data"


def _side_multiplicity(asset: str, keys: list, assets: dict) -> str:
    """指向方这一端的基数：列在它的粒度键里 → 每个对象至多一行；否则零到多行。"""
    core = {_lc(c) for c in assets.get(asset, {}).get("grain_core", [])}
    if any(_lc(k["column"]) in core for k in keys) and len(core) == 1:
        return "0..1"
    return "0..N"


def direct_joins(net: dict) -> dict:
    """{对象名: [装了它的表…]}——指向同一个对象的任意两组键可以直接 join（取数时现算，不存）。"""
    return {o: list(h) for o, h in net["holders"].items()}


# ═══════════════════════════════════════════════════════════════
# 提醒（不拦）
# ═══════════════════════════════════════════════════════════════

def check_model(model, facts: dict, evidence: dict = None) -> dict:
    """对模型做一遍检查，返回 {gaps, reminders, status, unchecked, objects, key}。

    gaps        缺口：表没归属 / 归属多个、名字引用落不了地、主表的键不在粒度键里、指向的数据没对上又没交代
    reminders   提醒：其余一切，不影响出稿
    unchecked   没验证的指向 [(对象, 表, 列)]
    objects     每个对象的状态与原因
    status      verified（没有缺口，有主表的对象都已验证）/ draft
    """
    gaps, reminders, unchecked, ostatus = [], [], [], []
    cmap = check_map(evidence or {})
    assets = {a["name"]: a for a in facts["assets"]}

    def gap(where, message):
        gaps.append({"where": where, "message": message})

    def remind(where, message):
        reminders.append({"where": where, "message": message})

    if not isinstance(model, dict):
        gap("$", "模型必须是 JSON 对象")
        return {"gaps": gaps, "reminders": reminders, "status": "draft", "unchecked": unchecked, "objects": ostatus, "key": {}}

    # ── 形状：直接从 SPEC 走一遍 ──
    for path, kind, req, _doc in TOP_SPEC:
        v = model.get(path)
        if _empty(v):
            if req and kind in ("str", "str[]"):
                remind(path, f"{path} 没写")
            continue
        if not _kind_ok(v, kind):
            remind(path, f"{path} 应为{_TYPE_LABEL[kind]}，现在是 {type(v).__name__}，按空的读")
    if model.get("schema_version") != MODEL_SCHEMA_VERSION:
        remind("schema_version", f"schema_version 应为 {MODEL_SCHEMA_VERSION}，现在是 {model.get('schema_version')!r}")
    for n, o in enumerate(_items(model, "objects")):
        for path, kind, req, _doc in OBJECT_SPEC:
            parent, key = _locate(o, path)
            if parent is None:
                remind(f"objects[{n}].{path}", "上级不是对象，这一项读不到")
                continue
            v = parent.get(key)
            if _empty(v) or (kind == "str" and isinstance(v, str) and not v.strip()):
                if req and kind in ("str", "str[]"):
                    remind(f"objects[{n}].{path}", f"对象「{o.get('name', '')}」的 {path} 没写")
                continue
            if not _kind_ok(v, kind):
                remind(f"objects[{n}].{path}", f"对象「{o.get('name', '')}」的 {path} 应为{_TYPE_LABEL[kind]}，现在是 {type(v).__name__}，按空的读")

    net = build_network(model, facts, evidence)
    objs, names = net["objects"], net["names"]

    def asset_ok(name, where) -> bool:
        if str(name or "").strip() in assets:
            return True
        gap(where, f"引用了没登记的表 {name!r}（输入的表：{'、'.join(assets)}）")
        return False

    def column_ok(asset, column, where) -> bool:
        asset = str(asset or "").strip()
        if not asset_ok(asset, where):
            return False
        if _lc(column) in {_lc(c["name"]) for c in assets[asset]["columns"]}:
            return True
        gap(where, f"{asset} 里没有列 {column!r}（列名见那张表的资产说明书，或 `--stage inspect --asset {asset}`）")
        return False

    def support(item: dict, where):
        """写了 data 的信息有没有引用一笔有结论的检查；引用的检查存不存在。"""
        conf = str(item.get("confirmation") or "").strip()
        cited = cited_ids(item.get("evidence"))
        for cid in cited:
            if cid not in cmap:
                remind(where, f"引用的检查 {cid} 不存在（编号见 `--stage report`）")
        judged = [c for c in cited if c in cmap and cmap[c].get("holds") in (True, False)]
        if conf == "data" and not judged:
            remind(where, "写了 data（数据验证过），但 evidence 里没有引用有结论的检查——"
                          "在 evidence 里写检查编号（如 O003，成立或不成立都算）；没查过就改回 static")
        if conf and conf not in CONFIRMATIONS:
            remind(where, f"确认程度 {conf!r} 不在 {CONFIRMATIONS} 里，按原样显示")

    no_evidence = []

    def noted(label, item, where):
        if not _strs(item.get("evidence")):
            no_evidence.append(label)
        support(item, where)

    # ── 名字是引用的键：不能空、不能重 ──
    for label, items in (("对象", objs), ("动作", _items(model, "actions"))):
        ns = [str(x.get("name") or "").strip() for x in items]
        dup = sorted({x for x in ns if x and ns.count(x) > 1})
        if dup:
            gap(label, f"{label}名重复：{'、'.join(dup)}——名字是别处引用的键，不能重")
    action_names = {str(x.get("name") or "").strip() for x in _items(model, "actions")} - {""}

    # ── 每张表的归属：恰好一个对象 ──
    for a in facts["assets"]:
        homes = net["member_of"].get(a["name"], [])
        if not homes:
            gap("objects.members", f"表 {a['name']} 没有归属：把它列进它所属对象的 members（它的行是谁的事，就归谁）")
        elif len(homes) > 1:
            gap("objects.members", f"表 {a['name']} 归进了多个对象：{'、'.join(homes)}——一张表只归一个对象")

    # ── 对象 ──
    key_info = {}
    for n, o in enumerate(objs):
        w = f"objects[{n}]"
        nm = o["name"]
        source, key = str(o.get("source") or "").strip(), str(_obj(o.get("key")).get("column") or "").strip()
        noted(f"对象「{nm}」", o, w)
        dangling = source.lower() == "null" or not source
        if source.lower() == "null":
            remind(w + ".source", f"对象「{nm}」的 source 写成了字符串 \"null\"——没有主表就写 JSON 的 null（或不写）")
        info = {"name": nm, "dangling": dangling, "column": key, "in_grain": None, "source_status": "", "pointers": 0,
                "verified": 0, "by_threshold": 0, "warned": 0, "refuted": 0, "unchecked": 0, "weak": 0, "weak_warn": 0}
        ps = net["by_object"].get(nm, [])
        info["pointers"] = len(ps)
        if not dangling:
            if asset_ok(source, w + ".source") and key:
                if column_ok(source, key, w + ".key.column"):
                    main = assets[source]
                    in_grain = _lc(key) in {_lc(c) for c in main["grain_core"]}
                    info.update({"in_grain": in_grain, "source_status": main["status"]})
                    if not in_grain:
                        gap(w + ".key.column", f"对象「{nm}」的标识列 {key} 不在主表 {source} 的粒度键里（粒度键：{', '.join(main['grain']) or '未写'}）"
                                                "——那样一个对象在那张表里就不止一行；换标识列，或换主表")
                    elif main["status"] != "verified":
                        remind(w + ".source", f"主表 {source} 的资产说明书还是「{main['status'] or '草稿'}」："
                                              "对象标识是否唯一沿用那张表的粒度键检查，它没到已验证，这里也到不了")
                if main["subject"] and nm not in main["subject"] and main["subject"] not in nm:
                    remind(w + ".source", f"主表 {source} 的说明书说它关于「{main['subject']}」，而对象名是「{nm}」——确认是同一个对象的说法")
            elif not key:
                gap(w + ".key.column", f"对象「{nm}」有主表 {source or '（没写）'} 却没写标识列 key.column")
            if str(o.get("source") or "").strip() and source not in [str(m.get("asset") or "").strip() for m in _items(o, "members")]:
                remind(w + ".members", f"对象「{nm}」的主表 {source} 没列在 members 里（渲染时按主表算，最好写上）")
            if not ps and len(_items(o, "members")) <= 1:
                remind(w, f"对象「{nm}」既没有指向它的列、也没有别的成员表：确认它是一个对象，还是某个对象的组成部分")
        else:
            if ps and not key:
                remind(w + ".key.column", f"对象「{nm}」没有主表，键列名留空也行；写上常见的那个列名（如 {ps[0]['column']}）更好读")
        key_info[nm] = info
        for si, s in enumerate(_items(o, "state")):
            noted(f"状态「{s.get('name', '')}」", s, f"{w}.state[{si}]")
            column_ok(s.get("asset"), s.get("column"), f"{w}.state[{si}].column")
        for ci, c in enumerate(_items(o, "classifications")):
            noted(f"分类「{c.get('name', '')}」", c, f"{w}.classifications[{ci}]")
            by = _obj(c.get("by"))
            column_ok(by.get("asset"), by.get("column"), f"{w}.classifications[{ci}].by")
        for mi, m in enumerate(_items(o, "members")):
            if asset_ok(m.get("asset"), f"{w}.members[{mi}].asset") and not str(m.get("role") or "").strip():
                remind(f"{w}.members[{mi}].role", f"表 {m.get('asset')} 在对象「{nm}」里没写角色（主表 / 明细 / 观察记录 …）")
        for gi, _gn, ii, it in _prop_items(o):
            where = f"{w}.properties[{gi}].items[{ii}]"
            s = _obj(it.get("source"))
            if s.get("asset") and column_ok(s.get("asset"), s.get("column"), where + ".source"):
                if s.get("family") and str(s["family"]).strip() not in {g["id"] for g in assets[str(s["asset"])]["groups"]}:
                    remind(where + ".source.family", f"表 {s['asset']} 里没有族 {s['family']!r}")
            for ci, c in enumerate(_items(it, "copies")):
                asset_ok(c.get("asset"), f"{where}.copies[{ci}]")

    # ── 指向：一列只能指向一个对象；角色；数据有没有对上 ──
    for n, o in enumerate(objs):
        w = f"objects[{n}].pointers"
        nm, seen = o["name"], {}
        for pi, p in enumerate(net["by_object"].get(nm, [])):
            pw = f"{w}[{pi}]"
            tag = f"{p['asset']}.{p['column']} → {nm}"
            other_key = next((x["name"] for x in objs if x["name"] != nm and str(x.get("source") or "").strip() == p["asset"]
                              and _lc(_obj(x.get("key")).get("column")) == _lc(p["column"])), "")
            if other_key:
                gap(pw, f"{tag}：这一列是对象「{other_key}」主表的键——一列只能指向一个对象")
            if p["home"] and p["to_given"]:
                column_ok(str(o.get("source") or "").strip(), p["to"], pw + ".to")   # 指到主表的哪一列：指向检查按它关联
            if p["home"] and not p["to"]:
                gap(pw, f"{tag}：指到主表的哪一列没写（to），对象块也没写 key.column——指向检查按 列 = 主表的那一列 关联，没它起草不了")
            if column_ok(p["asset"], p["column"], pw):
                c = next((x for x in assets[p["asset"]]["columns"] if _lc(x["name"]) == _lc(p["column"])), None)
                if c and c["role"] not in ("relation", "dimension"):
                    remind(pw, f"{tag}：这列在 {p['asset']} 的资产说明书里的角色是 {ROLE_LABELS.get(c['role'], c['role'])}，不是关系——确认它真的装的是对象的标识")
                if p["asset"] == str(o.get("source") or "").strip() and _lc(p["column"]) == _lc(_obj(o.get("key")).get("column")):
                    remind(pw, f"{tag}：主表自己的键列，不用记成指向")
            if p["duplicate_of"] and p["duplicate_of"] != nm:
                gap(pw, f"{tag}：这一列已经指向对象「{p['duplicate_of']}」了——一列只能指向一个对象")
            elif (p["asset"].lower(), _lc(p["column"])) in seen:
                remind(pw, f"{tag}：在这一块里重复了")
            seen[(p["asset"].lower(), _lc(p["column"]))] = True
            if not str(p.get("role") or "").strip():
                remind(pw, f"{tag}：没写角色名（取数时按它挑键）——不合适再改，默认按列的中文名")
            if p.get("reliable") is False and not str(p.get("issue") or "").strip():
                remind(pw, f"{tag}：标了失效（reliable: false）但没写原因（issue）")
            support(p, pw)
            info = key_info[nm]
            st = p["verification"]
            if st == "unchecked":
                unchecked.append(nm)
                info["unchecked"] += 1
            elif st == "refuted":
                info["refuted"] += 1
                s = p["stats"] or {}
                gap(pw, f"{tag}：数据没对上（{_n(s.get('notnull_cnt'))} 个非空值里 {_n(s.get('orphan_cnt'))} 个在主表里找不到）——"
                        "这组键不能用于取数就标 reliable: false 并在 issue 里写原因；指向错了就改")
            elif st == "data_warn":
                info["warned"] += 1
            elif st == "data_ok":
                info["verified"] += 1
                info["by_threshold"] += 1
            elif st == "weak":
                info["weak"] += 1
            elif st == "weak_warn":
                info["weak_warn"] += 1
                remind(pw, f"{tag}：对象「{nm}」没有主表，和指向它的其它列两两对照对不上（没有共同的取值）——确认这几列装的是同一个对象的标识；"
                           "不是就分开建对象，或标 reliable: false 并写 issue")
            else:
                info["verified"] += 1
            if not _strs(p.get("evidence")):
                no_evidence.append(tag)

    # ── 每个对象的状态 ──
    for o in objs:
        info = key_info[o["name"]]
        if info["dangling"]:
            info["status"] = "dangling"
            if info["weak"] and not info["weak_warn"]:
                info["why"] = [f"没有主表（没做过资产分析的维度）：不做指向检查；{info['weak']} 组指向两两对照都对得上（弱验证）"]
            elif info["weak_warn"]:
                info["why"] = [f"没有主表：不做指向检查；{info['weak_warn']} 组指向和别的指向对不上（弱验证没过）"]
            elif info["pointers"] >= 2:
                info["why"] = [f"没有主表：不做指向检查；{info['pointers']} 组指向可以两两对照（弱验证），还没跑"]
            else:
                info["why"] = ["网里没有它的主表：不做指向检查，指向它的列只能凭名字 / 血缘认（只有一组指向，弱验证也做不了）"]
        elif info["in_grain"] is not True or info["refuted"] or info["unchecked"] or info["source_status"] != "verified":
            info["status"] = "draft"
            info["why"] = ([] if info["in_grain"] is True else [f"标识列 {info['column'] or '（没写）'} 不在主表的粒度键里"]) + \
                           ([f"指向未验证 {info['unchecked']} 条"] if info["unchecked"] else []) + \
                           ([f"指向数据没对上 {info['refuted']} 条"] if info["refuted"] else []) + \
                           ([] if info["source_status"] == "verified" else ["主表的说明书未到已验证"])
        else:
            info["status"] = "verified"
            info["why"] = []
        ostatus.append(info)

    # ── 动作 ──
    for n, a in enumerate(_items(model, "actions")):
        w = f"actions[{n}]"
        nm = str(a.get("name") or "").strip() or f"#{n}"
        target = str(a.get("acts_on") or "").strip()
        if target and target not in net["names"] and target not in assets:
            gap(w + ".acts_on", f"动作「{nm}」作用于的 {target!r} 既不是对象名也不是表名")
        for ri, rec in enumerate(_items(a, "recorded_in")):
            if asset_ok(rec.get("asset"), f"{w}.recorded_in[{ri}].asset"):
                for col in rec.get("columns") or []:
                    column_ok(rec.get("asset"), col, f"{w}.recorded_in[{ri}].columns")
        if not _items(a, "recorded_in"):
            remind(w + ".recorded_in", f"动作「{nm}」没写记录在哪（recorded_in；确实没有记录就在 notes 里说明）")
        noted(f"动作「{nm}」", a, w)

    # ── 上游的门槛：每张表的资产说明书都要已验证——校验过才能作为依据（用户定调：不然对象级又得自己跑一遍）──
    for name, a in assets.items():
        if a.get("status") != "verified":
            gap("objects.members", f"表 {name} 的资产说明书还没验证（{a.get('status') or '草稿'}）——校验过才能作为依据：先回到资产本体技能把它验证到已验证")

    # ── 成员表和主表连没连上；粒度键相同的表 ──
    for o in objs:
        nm, source = o["name"], str(o.get("source") or "").strip()
        if not source:
            continue
        linked = {p["asset"] for p in net["by_object"].get(nm, [])}
        for m in _items(o, "members"):
            asset = str(m.get("asset") or "").strip()
            if asset and asset != source and asset not in linked:
                remind(f"objects[{nm}].members", f"表 {asset} 归在对象「{nm}」里，但没有一列直接指向主表 {source}"
                                                   "——它挂在圈里另一张表上（经几跳才到主表），或者是归错了；对的话不用改")
    for g in facts.get("same_grain") or []:          # 粒度键相同的表：行数也相同的多半是同一份数据
        rows = [x.get("rows") for x in g["assets"]]
        if len(rows) > 1 and all(r is not None for r in rows) and len(set(rows)) == 1:
            remind("objects.members", f"{'、'.join(x['asset'] for x in g['assets'])} 粒度键相同（{', '.join(g['columns'])}）、行数都是 {rows[0]}"
                                      "——疑似重复，核对后留一张，另一张在 note 里注明")
    if net["unassigned"]:
        us = net["unassigned"]
        remind("objects.pointers", f"有 {len(us)} 个关系列还没归指向（不是自己的身份、也不在任何对象的 pointers 里）："
                                   + "、".join(f"{u['asset']}.{u['column']}" for u in us[:8]) + ("…" if len(us) > 8 else "")
                                   + "——指向没接入的对象就建一个 source 为 null 的对象；不是真的关系列就不管它")

    # ── 一致性问题 ──
    for n, i in enumerate(_items(model, "issues")):
        w = f"issues[{n}]"
        if not str(i.get("text") or "").strip():
            remind(w + ".text", "一致性问题没写内容")
        if not _strs(i.get("evidence")):
            remind(w, "一致性问题要带依据：哪笔检查、哪个数字")
        for x in i.get("affects") or []:
            x = str(x).strip()
            if x and x not in net["names"] and x not in action_names and x not in assets:
                gap(w + ".affects", f"影响到的 {x!r} 不是对象名、表名，也不是动作名")

    # ── 对象之间的关系：每一对起个名字（≤ 4 字），全网图边上写它 ──
    rels = net["relations"]
    unnamed = [r for r in rels if r["unnamed"]]
    if unnamed:
        remind("relations", f"有 {len(unnamed)} 对对象之间的关系还没起名（不超过 {RELATION_NAME_MAX} 个字）——全网图的边上写它；"
                            "写一块 {\"relations\": [{\"from\", \"to\", \"name\"}]} put 进来（from 是存着对方标识的那一方）。"
                            "待起名：" + "；".join(f"{r['from']} → {r['to']}（角色：{'、'.join(r['roles']) or '—'}）" for r in unnamed[:8])
                            + ("…" if len(unnamed) > 8 else ""))
    for r in rels:
        if r["name"] and len(r["name"]) > RELATION_NAME_MAX:
            remind("relations", f"关系「{r['from']} → {r['to']}」的名字「{r['name']}」超过了 {RELATION_NAME_MAX} 个字——简短一个词")
    for (a, b), nm in net["relation_names"].items():
        if (a, b) not in {(r["from"], r["to"]) for r in rels}:
            remind("relations", f"写了关系「{a} → {b}」的名字「{nm}」，但这两圈之间没有指向（或名字引用的对象不存在）——检查对象名，或先补指向")
    if no_evidence:
        remind("evidence", f"有 {len(no_evidence)} 条信息没写依据：{'、'.join(no_evidence[:12])}" + ("…" if len(no_evidence) > 12 else ""))
    ok = not gaps and all(o["status"] in ("verified", "dangling") for o in ostatus)
    return {"gaps": gaps, "reminders": reminders, "status": "verified" if ok else "draft",
            "unchecked": unchecked, "objects": ostatus, "key": key_info, "network": net}


def _empty(v) -> bool:
    return v is None or v == "" or v == [] or v == {}


def _kind_ok(v, kind: str) -> bool:
    if kind == "str|null":
        return isinstance(v, str) or v is None
    kinds = {"str": str, "str[]": list, "obj": dict, "obj[]": list, "num": (int, float)}
    return isinstance(v, kinds[kind]) and not (kind == "num" and isinstance(v, bool))


def _locate(obj, path: str):
    parts = path.split(".")
    cur = obj
    for key in parts[:-1]:
        if not isinstance(cur, dict) or not isinstance(cur.get(key), dict):
            return None, parts[-1]
        cur = cur[key]
    return (cur if isinstance(cur, dict) else None), parts[-1]


def _prop_items(o: dict) -> list:
    return [(gi, gn, n, it) for gi, (gn, its) in enumerate(_property_groups(o)) for n, it in enumerate(its)]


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
    for sep in ("（", "，", "；"):
        t = t.split(sep)[0]
    return t.strip()


def enrich_nodes(net: dict, facts: dict, object_dir="") -> list:
    """每张表一个节点：归哪个对象、装了哪些指向（出去的）、作为主表被谁指着（进来的）、能和谁直连、说明书状态。"""
    twins = _twins(facts)
    holders = net["holders"]
    out = []
    for a in facts["assets"]:
        name = a["name"]
        html = Path(a["dir"]) / "asset_manual.html"
        link = ""
        if html.exists() and object_dir:
            try:
                link = os.path.relpath(html, object_dir).replace(os.sep, "/")
            except ValueError:
                link = str(html)
        outs = net["out_of"].get(name, [])
        direct = {}
        for p in outs:
            direct[p["object"]] = [x for x in holders.get(p["object"], []) if x != name]
        out.append({"asset": name, "object": (net["member_of"].get(name) or [""])[0], "member_of": net["member_of"].get(name, []),
                    "role": next((str(m.get("role") or "") for o in net["objects"] if o["name"] in net["member_of"].get(name, [])
                                  for m in _items(o, "members") if str(m.get("asset") or "").strip() == name), ""),
                    "home_of": [o["name"] for o in net["objects"] if str(o.get("source") or "").strip() == name],
                    "grain": ", ".join(a["grain"]), "grain_core": list(a["grain_core"]), "partition_columns": list(a["partition_columns"]),
                    "one_sentence": a["one_sentence"], "subject": a["subject"], "rows": a.get("rows"), "table": a["table"],
                    "time_basis": _short_time(a["time_basis"]), "manual_status": a["status"], "manual_html": link,
                    "pointers_out": [{"object": p["object"], "column": p["column"], "to": p["to"], "role": p["role_shown"],
                                      "reliable": p.get("reliable") is not False, "verification": p["verification"]} for p in outs],
                    "pointers_in": [{"asset": p["asset"], "column": p["column"], "to": p["to"], "role": p["role_shown"],
                                     "verification": p["verification"]} for o in net["objects"] if str(o.get("source") or "").strip() == name
                                    for p in net["by_object"].get(o["name"], [])],
                    "direct": direct, "same_as": twins.get(name, []), "same_grain_as": twins.get(name + "#grain", [])})
    return out


def materialize(model: dict, facts: dict, evidence: dict = None, object_dir="") -> dict:
    """模型的全量结构化内容：模型写的部分 + 工具推的网（节点、边、直连）+ 验证状态、检查记录、提醒。"""
    model = model if isinstance(model, dict) else {}
    cmap = check_map(evidence or {})
    result = check_model(model, facts, evidence)
    net = result["network"]
    out = json.loads(json.dumps(model, ensure_ascii=False)) if isinstance(model, dict) else empty_model()
    oinfo = {o["name"]: o for o in result["objects"]}
    objs_out = []
    for o in net["objects"]:
        info = oinfo[o["name"]]
        ps = net["by_object"].get(o["name"], [])
        objs_out.append({**o, "cited": cited_ids(o.get("evidence")), "status": info["status"], "why": info["why"],
                         "holders": net["holders"].get(o["name"], []),
                         "pointers": [{k: v for k, v in p.items() if k not in ("member_of",)} for p in ps],
                         "edges": [e for e in net["edges"] if e["object"] == o["name"]],
                         "actions": [str(a.get("name") or "") for a in _items(out, "actions") if str(a.get("acts_on") or "").strip() == o["name"]]})
    out["objects"] = objs_out
    for a in _items(out, "actions"):
        a["cited"] = cited_ids(a.get("evidence"))
    out["nodes"] = enrich_nodes(net, facts, object_dir)
    out["edges"] = net["edges"]
    out["links"] = net["links"]                       # 画网用：每条指向一条连线（表 → 主表，或表 → 没主表对象的虚节点）
    out["virtual_nodes"] = net["virtual"]             # 没主表、有指向的对象：网里的虚节点
    out["relations"] = net["relations"]               # 对象之间的关系（边上写的名字）
    out["direct_joins"] = direct_joins(net)
    out["unassigned"] = net["unassigned"]
    ev = evidence or {}
    out["checks"] = [{"id": c["id"], "kind": c.get("kind", ""), "assets": c.get("assets", []),
                      "purpose": c.get("purpose", ""), "claim": c.get("claim", ""), "holds": c.get("holds"),
                      "sql": c.get("sql", ""), "scope": c.get("scope", ""), "claim_type": c.get("claim_type", ""),
                      "result": ", ".join(f"{k}={v}" for k, v in zip(c.get("columns") or [], (c.get("rows") or [[""]])[0]))}
                     for c in ev.get("checks") or []]
    out["profile"] = ev.get("profile")
    out["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    out["status"] = result["status"]
    cov = {"assets": len(facts["assets"]), "verified_manuals": sum(1 for a in facts["assets"] if a.get("status") == "verified"),
           "objects": len(net["objects"]), "dangling": sum(1 for o in result["objects"] if o["dangling"]),
           "verified_objects": sum(1 for o in result["objects"] if o["status"] == "verified"),
           "pointers": len(net["pointers"]), "edges": len(net["edges"]),
           "unassigned": len(net["unassigned"]),
           "pointer_states": {s: sum(1 for p in net["pointers"] if p["verification"] == s)
                             for s in ("data", "data_ok", "data_warn", "refuted", "unchecked", "weak", "weak_warn", "static")},
           "by_threshold": sum(1 for p in net["pointers"] if p["verification"] == "data_ok"),
           "relations": len(net["relations"]), "unnamed_relations": sum(1 for r in net["relations"] if r["unnamed"])}
    out["coverage"] = cov
    out["reminders"] = {"gaps": result["gaps"], "reminders": result["reminders"]}   # notes 是模型写的说明，别占这个名字
    return out


def drill_payload(facts: dict) -> dict:
    """网页视图下钻用的东西：各表的族与列（取自各表的资产说明书）。"""
    out = {}
    for a in facts["assets"]:
        cols = {c["id"]: c for c in a["columns"]}
        out[a["name"]] = {"status": a["status"], "row": a["one_sentence"], "subject": a.get("subject", ""),
                          "grain": list(a.get("grain") or []), "grain_core": list(a.get("grain_core") or []),
                          "pk": list(a.get("pk") or []), "partition_columns": list(a.get("partition_columns") or []),
                          "rows": a.get("rows"), "table": a.get("table", ""), "families": [
            {"id": g["id"], "name": g["name"], "role": g["role"], "meaning": g["meaning"],
             "columns": [c for i in g["fields"] for c in [next((x for x in a["columns"] if x["name"] == i), None)] if c]}
            for g in a["groups"]]}
    return out


# ═══════════════════════════════════════════════════════════════
# 网页视图（给人看的；与 Markdown、json 同一份内容）
# ═══════════════════════════════════════════════════════════════

def render_html(full: dict, facts: dict, template: str = "") -> str:
    """object_model.html：模型 + 各表的族与列（下钻用）塞进自带数据的页面。模板里只有一个 __PAYLOAD__ 槽。"""
    tpl = template or _TEMPLATE.read_text(encoding="utf-8")
    payload = json.dumps({"model": full, "assets": drill_payload(facts)}, ensure_ascii=False).replace("</", "<\\/")
    return tpl.replace("__PAYLOAD__", payload)
