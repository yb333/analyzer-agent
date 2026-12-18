#!/usr/bin/env python3
"""semantic_card —— 本体卡（资产说明书·语义视角 的语义层）。

卡的九块：抬头、一句话、对象、事件或观测、属性、关系、枚举、约束、证据与待裁决。
模型起草（card.json），工具做三件事：
    card_template(pack)      给模型一个已填好骨架的卡模板（族/例外/粒度/约束都已就位，
                             模型只填名字、定义、角色与取舍）
    validate_card(card, pack) 形式校验（六条不变量），不改卡、只报带定位的错误
    render_manual(card, pack) 渲染成 Markdown 说明书初稿

六条不变量：
    守恒      每个字段恰好归一处：骨架（粒度键/对象身份/技术列）、某个族、或例外
    引用完整  所有 F/G 编号必须在证据包里真实存在
    等级不可升 模型只能写 proposal / static；写 data 必须有回填的数据证据支撑；
              「人定」不开放（定案由人，不由模型）
    枚举合法  角色/行类型/关系/基数/确认程度只能取约定值
    名实      枚举的每个取值必须能在逻辑声明或实际取值里找到
    必验必验  状态从「草稿」升到「已验证」要求粒度、每个身份候选、全字段剖析都有数据
   （裁决优先：人裁决过的条目模型不得改写——裁决记录是后续步骤，本版未开放）

Author: 院博
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from semantic_verify import field_flags, mandatory_status

CARD_SCHEMA_VERSION = "0.1"

ROLES = ("identity", "measure", "category", "flag", "time", "technical", "attribute")
ROLE_LABELS = {"identity": "标识", "measure": "度量", "category": "分类", "flag": "标志",
               "time": "时间", "technical": "技术", "attribute": "描述"}
ROW_TYPES = ("object", "event", "observation", "relation", "unknown")
ROW_TYPE_LABELS = {"object": "对象当前态", "event": "事件", "observation": "观测",
                   "relation": "关系载体", "unknown": "未定（证据不足，需人判断）"}
OBJECT_RELATIONS = ("is_object", "observed", "referenced")
OBJECT_RELATION_LABELS = {"is_object": "这张表就是它本身", "observed": "这张表是关于它的记录",
                          "referenced": "这张表引用它"}
CARDINALITIES = ("n:1", "1:1", "n:m", "1:n", "unknown")
CONFIRMATIONS = ("proposal", "static", "data")
CONFIRMATION_LABELS = {"proposal": "提议", "static": "静态坐实", "data": "数据坐实"}
CONSTRAINT_KINDS = ("unique", "not_null", "domain", "order", "reference", "other")
PENDING_KINDS = ("contradiction", "question", "unverified", "data_refuted")
PENDING_LABELS = {"contradiction": "矛盾", "question": "疑问", "unverified": "待验证",
                  "data_refuted": "数据否证"}
ENUM_SOURCES = ("logic", "data", "both")

_BASIS_LABELS = {"same_origin": "同源", "same_shape": "同形", "same_naming": "同名形态"}
_REQUIRED_TOP = ("schema_version", "asset", "one_sentence", "row_type", "objects", "properties")


# ═══════════════════════════════════════════════════════════════
# 结构说明与模板
# ═══════════════════════════════════════════════════════════════

def card_schema_doc() -> str:
    """卡的结构说明（markdown）——`--stage schema` 打印给模型看。"""
    return f"""# 本体卡结构（schema_version {CARD_SCHEMA_VERSION}）

一张资产一张卡，JSON 对象。顶层字段：

| 字段 | 必填 | 形态 | 说明 |
|---|---|---|---|
| schema_version | 是 | 字符串 | 固定 `"{CARD_SCHEMA_VERSION}"` |
| asset | 是 | 字符串 | 证据包 `asset.name`，原样填 |
| one_sentence | 是 | 字符串 | 一句话：这是关于「谁」的什么表，一行是什么 |
| row_type | 是 | 对象 | `kind`（{', '.join(ROW_TYPES)}）、`grain_fields`（字段编号数组）、`time_basis`、`evidence`、`confirmation` |
| objects | 是 | 数组 | 每项：`name`、`relation`（{', '.join(OBJECT_RELATIONS)}）、`identity_fields`、`evidence`、`confirmation` |
| properties | 是 | 数组 | 每项二选一：`family`（族编号，可带 `exclude` 排除个别成员）或 `fields`（字段编号数组）；另有 `role`、`name`、`definition`、`axis`、`evidence`、`confirmation` |
| relations | 否 | 数组 | 每项：`target_object`、`fields`、`cardinality`（{', '.join(CARDINALITIES)}）、`mandatory`（true/false/"unknown"）、`evidence`、`confirmation` |
| enums | 否 | 数组 | 每项：`field`、`name`、`values`（`[{{"value":…, "label":…}}]`）、`basis`（判断依据字段编号数组）、`source`（{'/'.join(ENUM_SOURCES)}）、`confirmation` |
| constraints | 否 | 数组 | 每项：`kind`（{', '.join(CONSTRAINT_KINDS)}）、`text`、`fields`、`evidence`、`confirmation` |
| technical_fields | 否 | 数组 | 技术列（审计/批次/常量），字段编号 |
| pending | 否 | 数组 | 每项：`kind`（{', '.join(PENDING_KINDS)}）、`text`、`fields` |

- `role` 只能取：{', '.join(f'{k}（{v}）' for k, v in ROLE_LABELS.items())}
- `confirmation` 只能取：{', '.join(f'{k}（{v}）' for k, v in CONFIRMATION_LABELS.items())}。
  模型只能写 proposal / static；data 必须有数据证据支撑，否则校验会退回。
- 守恒：每个字段恰好归一处——骨架（粒度键 / 对象身份 / 技术列，这三者算同一个桶，可以互相重叠）、
  某个族、或例外（properties.fields）。族里的成员如果同时是骨架，用 `exclude` 把它从族里排除。
- 名实：枚举的每个取值必须能在逻辑声明（CASE 的结果取值）或实际取值（数据验证）里找到。
"""


def _role_from_field(f: dict) -> str:
    hint = f.get("role_hint") or ""
    if hint in ("identity", "measure", "category", "flag", "time", "technical"):
        return hint
    if hint == "descriptive":
        return "attribute"
    return {"value": "technical", "direct": "attribute", "aggregate": "measure",
            "pivot": "measure", "window": "measure"}.get(f.get("transform_type"), "attribute")


def card_template(pack: dict) -> dict:
    """已填好骨架的卡模板：族、例外、粒度、技术列、约束都已就位，模型补业务名与定义。"""
    by_id = {f["id"]: f for f in pack["fields"]}
    id_of = {f["name"]: f["id"] for f in pack["fields"]}
    sk = pack["skeleton"]
    hint = sk.get("row_type_hint") or {}
    top = sk["identity_candidates"][0] if sk["identity_candidates"] else {"ids": [], "names": [], "bases": [], "sources": []}
    time_ids = set(sk["time_field_ids"])
    obj_ids = [i for i in top["ids"] if i not in time_ids] or list(top["ids"])
    in_family = {i for f in pack["families"] for i in f["member_ids"]}
    skeleton_ids = set(top["ids"]) | set(sk["technical_field_ids"])

    props = []
    for fam in pack["families"]:
        roles = Counter(_role_from_field(by_id[i]) for i in fam["member_ids"])
        top_role, top_n = roles.most_common(1)[0]
        if top_n < len(fam["member_ids"]):
            top_role = "attribute"      # 角色混杂（借来的属性块）：默认按描述属性，模型再细分
        entry = {
            "family": fam["id"], "role": top_role,
            "name": "", "definition": "", "axis": " × ".join(x["label"] for x in fam["axis"]),
            "confirmation": "static" if fam["confirmed"] else "proposal",
            "evidence": ["+".join(_BASIS_LABELS[b] for b in fam["basis"])]
                        + ([f"来源 {', '.join(fam['origin_tables'])}"] if fam["origin_tables"] else [])
                        + ([f"固定词 {', '.join(fam['fixed_tokens'])}"] if fam["fixed_tokens"] else []),
        }
        # 族里同时是骨架（粒度键/对象身份/技术列）的成员，从族里排除——守恒要求只归一处
        clash = [i for i in fam["member_ids"] if i in skeleton_ids]
        if clash:
            entry["exclude"] = clash
        props.append(entry)
    for f in pack["fields"]:
        if f["id"] in in_family or f["id"] in skeleton_ids:
            continue
        props.append({
            "fields": [f["id"]], "role": _role_from_field(f),
            "name": f["comment"] or "", "definition": f["expression"][:200],
            "axis": "", "confirmation": "proposal",
            "evidence": [f"转换类型 {f['transform_type']}"] + ([f"来源 {', '.join(f['origin_tables'])}"]
                                                             if f["origin_tables"] else []),
        })
    c = pack["constraints"]
    pk_ids = [id_of[n] for n in c["pk"] if n in id_of]
    constraints = []
    if pk_ids:
        constraints.append({"kind": "unique", "text": f"({', '.join(c['pk'])}) 唯一", "fields": pk_ids,
                            "evidence": ["DDL 主键"] + [f"质量规则 {d['rule_number']}" for d in c["dq"]
                                                     if d.get("unique_columns") and set(d["unique_columns"]) == set(c["pk"])],
                            "confirmation": "static"})
    for uk in c["unique_keys"]:
        uk_ids = [id_of[n] for n in uk if n in id_of]
        if uk_ids and set(uk) != set(c["pk"]):
            constraints.append({"kind": "unique", "text": f"({', '.join(uk)}) 唯一", "fields": uk_ids,
                                "evidence": ["DDL 唯一键"], "confirmation": "static"})
    if c["not_null"]:
        constraints.append({"kind": "not_null", "text": "这些列非空",
                            "fields": [id_of[n] for n in c["not_null"] if n in id_of],
                            "evidence": ["DDL NOT NULL"], "confirmation": "static"})
    relations = []
    for r in pack.get("relations") or []:
        if r.get("carried_field_ids"):
            relations.append({"target_object": "", "fields": [r["carried_field_ids"][0]],
                              "cardinality": "unknown",
                              "mandatory": True if r.get("join_type") == "INNER JOIN" else "unknown",
                              "evidence": [f"{r['join_type']} {r['condition']}"],
                              "confirmation": "proposal"})
    return {
        "schema_version": CARD_SCHEMA_VERSION,
        "asset": pack["asset"]["name"],
        "one_sentence": "",
        "row_type": {"kind": hint.get("kind", "unknown"), "grain_fields": list(top["ids"]),
                     "time_basis": "",
                     "evidence": [f"身份候选依据：{'、'.join(top.get('base_labels') or top['bases'])}"]
                                 + list(hint.get("bases") or []),
                     "confirmation": "static" if (top.get("confirmed") and hint.get("confirmed")) else "proposal"},
        "objects": [{"name": "", "relation": "observed" if hint.get("kind") == "observation" else "is_object",
                     "identity_fields": obj_ids,
                     "evidence": [f"身份候选依据：{'、'.join(top.get('base_labels') or top['bases'])}"],
                     "confirmation": "static" if top.get("confirmed") else "proposal"}] if top["ids"] else [],
        "properties": props,
        "relations": relations,
        "enums": [],
        "constraints": constraints,
        "technical_fields": list(sk["technical_field_ids"]),
        "pending": [],
    }


def load_card(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save_card(card: dict, path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(card, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


# ═══════════════════════════════════════════════════════════════
# 形式校验
# ═══════════════════════════════════════════════════════════════

def validate_card(card, pack: dict) -> list:
    """六条不变量。返回 [{rule, where, message}]；空列表=通过。只读，不改卡。"""
    errors = []

    def err(rule, where, message):
        errors.append({"rule": rule, "where": where, "message": message})

    if not isinstance(card, dict):
        err("形状", "$", "卡必须是 JSON 对象")
        return errors
    for key in _REQUIRED_TOP:
        if key not in card:
            err("形状", key, f"缺少必需的顶层字段 {key}")
    if errors:
        return errors

    fby = {f["id"]: f for f in pack["fields"]}
    fam = {f["id"]: f for f in pack["families"]}
    de = pack.get("data_evidence") or {}
    dfields = de.get("fields") or {}
    grain_ok = {tuple(g["names"]) for g in de.get("grain") or [] if g.get("unique") is True}
    flags = field_flags(pack)
    place = defaultdict(list)
    skeleton = set()

    def names_of(ids):
        return [fby[i]["name"] for i in (ids or []) if i in fby]

    def ids_ok(ids, where):
        out = []
        for i in ids or []:
            if i not in fby:
                err("引用完整", where, f"字段编号 {i} 在证据包里不存在")
            else:
                out.append(i)
        return out

    def conf_ok(c, where, allowed):
        if c not in allowed:
            err("枚举合法", where, f"确认程度 {c!r} 不在允许值 {allowed} 内"
                                 + ("；定案由人，模型不能写" if c == "human" else ""))
            return False
        return True

    def data_supports_unique(ids, where):
        if tuple(names_of(ids)) in grain_ok:
            return True
        if ids and all(flags.get(i) == "unique" for i in ids):
            return True
        err("等级不可升", where, "写了数据坐实，但数据证据里没有这组字段『唯一成立』的结论")
        return False

    def data_supports_identity(ids, where):
        """对象身份的数据支撑：整表唯一，或在观测/事件表里「身份 + 时间」是唯一键
        （每个时间切片内身份唯一——快照表里客户每天重复出现是正常的）。"""
        if data_supports_unique(ids, where):
            return True
        names = set(names_of(ids))
        grain_names = set(names_of((card.get("row_type") or {}).get("grain_fields")))
        if ((card.get("row_type") or {}).get("kind") in ("observation", "event")
                and names < grain_names and tuple(sorted(grain_names)) in grain_ok):
            errors.pop()  # 撤回上一条的「不唯一」：身份 + 时间成立
            return True
        return False

    if card.get("asset") != pack["asset"]["name"]:
        err("引用完整", "asset", f"asset 必须是证据包里的 {pack['asset']['name']!r}，现在是 {card.get('asset')!r}")
    if not str(card.get("one_sentence") or "").strip():
        err("形状", "one_sentence", "一句话不能为空")

    # ── 行类型（事件/观测）与粒度 ──
    rt = card.get("row_type") or {}
    if rt.get("kind") not in ROW_TYPES:
        err("枚举合法", "row_type.kind", f"只能取 {ROW_TYPES}")
    grain = ids_ok(rt.get("grain_fields"), "row_type.grain_fields")
    if not grain:
        err("形状", "row_type.grain_fields", "粒度字段不能为空")
    skeleton.update(grain)
    if conf_ok(rt.get("confirmation"), "row_type.confirmation", CONFIRMATIONS) \
            and rt.get("confirmation") == "data":
        data_supports_unique(grain, "row_type")

    # ── 对象 ──
    objs = card.get("objects")
    if not isinstance(objs, list) or not objs:
        err("形状", "objects", "至少要有 1 个对象")
    for n, o in enumerate(objs if isinstance(objs, list) else []):
        w = f"objects[{n}]"
        if not str(o.get("name") or "").strip():
            err("形状", w + ".name", "对象名不能为空")
        if o.get("relation") not in OBJECT_RELATIONS:
            err("枚举合法", w + ".relation", f"只能取 {OBJECT_RELATIONS}")
        ids = ids_ok(o.get("identity_fields"), w + ".identity_fields")
        skeleton.update(ids)   # 骨架是一个桶：粒度键、对象身份、技术列可以互相重叠
        if conf_ok(o.get("confirmation"), w + ".confirmation", CONFIRMATIONS) \
                and o.get("confirmation") == "data":
            data_supports_identity(ids, w)

    # ── 属性（族 / 例外）──
    props = card.get("properties")
    if not isinstance(props, list):
        err("形状", "properties", "必须是数组")
        props = []
    for n, p in enumerate(props):
        w = f"properties[{n}]"
        if not isinstance(p, dict):
            err("形状", w, "必须是对象")
            continue
        has_fam, has_fields = bool(p.get("family")), bool(p.get("fields"))
        if has_fam == has_fields:
            if not has_fam and "fields" in p:
                err("形状", w + ".fields", "字段清单不能为空")
            else:
                err("形状", w, "family 与 fields 必须且只能填一个")
            continue
        if p.get("role") not in ROLES:
            err("枚举合法", w + ".role", f"只能取 {ROLES}")
        if not str(p.get("name") or "").strip():
            err("形状", w + ".name", "属性名不能为空（族的业务名，或这个字段的业务名）")
        c = p.get("confirmation", "proposal")
        if c not in ("proposal", "static"):
            err("等级不可升", w + ".confirmation",
                "属性的确认程度只能写 proposal / static（数据坐实由枚举和约束承载）")
        if has_fam:
            f = fam.get(p.get("family"))
            if not f:
                err("引用完整", w + ".family", f"族 {p.get('family')} 不存在")
                continue
            excl = set(ids_ok(p.get("exclude"), w + ".exclude"))
            for i in f["member_ids"]:
                if i not in excl:
                    place[i].append(f"族 {f['id']}「{p.get('name')}」")
        else:
            ids = ids_ok(p.get("fields"), w + ".fields")
            if not ids:
                err("形状", w + ".fields", "字段清单不能为空")
            for i in ids:
                place[i].append(f"属性「{p.get('name')}」")

    for i in ids_ok(card.get("technical_fields"), "technical_fields"):
        skeleton.add(i)

    # ── 守恒：骨架是一个桶；骨架 / 某个族 / 例外 三者互斥，且每个字段必落一处 ──
    for f in pack["fields"]:
        spots = place.get(f["id"], [])
        if f["id"] in skeleton and spots:
            err("守恒", f["id"], f"字段 {f['id']} {f['name']} 已在骨架里（粒度键/对象身份/技术列），"
                                 f"又出现在：{'；'.join(spots)}——请只留一处")
        elif not spots and f["id"] not in skeleton:
            err("守恒", f["id"], f"字段 {f['id']} {f['name']}（{f['comment'] or '无中文名'}）没有归属："
                                 "请放进粒度键 / 对象身份 / 技术列 / 某个族 / 例外之一")
        elif len(spots) > 1:
            err("守恒", f["id"], f"字段 {f['id']} {f['name']} 重复归属：{'；'.join(spots)}")

    # ── 关系 ──
    for n, r in enumerate(card.get("relations") or []):
        w = f"relations[{n}]"
        if not str(r.get("target_object") or "").strip():
            err("形状", w + ".target_object", "关系指向的对象名不能为空")
        ids = ids_ok(r.get("fields"), w + ".fields")
        if r.get("cardinality") not in CARDINALITIES:
            err("枚举合法", w + ".cardinality", f"只能取 {CARDINALITIES}")
        if r.get("mandatory") not in (True, False, "unknown"):
            err("枚举合法", w + ".mandatory", '只能取 true / false / "unknown"')
        if conf_ok(r.get("confirmation", "proposal"), w + ".confirmation", CONFIRMATIONS) \
                and r.get("confirmation") == "data":
            rels = de.get("relations") or []
            if not any(any(x.get("field_id") == i for x in rels) for i in ids):
                err("等级不可升", w, "写了数据坐实，但数据证据里没有这些字段的引用检查或基数检查结果")

    # ── 枚举 ──
    for n, e in enumerate(card.get("enums") or []):
        w = f"enums[{n}]"
        fid = (ids_ok([e.get("field")], w + ".field") or [None])[0]
        if e.get("source") not in ENUM_SOURCES:
            err("枚举合法", w + ".source", f"只能取 {ENUM_SOURCES}")
        values = e.get("values")
        if not isinstance(values, list) or not values:
            err("形状", w + ".values", "枚举取值不能为空")
            continue
        if fid is None:
            continue
        declared, actual = set(), set()
        for b in [fid] + ids_ok(e.get("basis"), w + ".basis"):
            pairs = fby[b].get("case_pairs") or {}
            declared |= {p["label"] for p in pairs.get("pairs", [])}
            if pairs.get("default"):
                declared.add(pairs["default"])
            actual |= {str(v.get("value")) for v in (dfields.get(b) or {}).get("top_values") or []}
        for v in values:
            val = str((v or {}).get("value"))
            if val not in declared and val not in actual:
                err("名实", w, f"枚举取值 {val!r} 既不在逻辑声明的结果取值里，也不在实际取值里——没有依据")

    # ── 约束 ──
    for n, c in enumerate(card.get("constraints") or []):
        w = f"constraints[{n}]"
        if c.get("kind") not in CONSTRAINT_KINDS:
            err("枚举合法", w + ".kind", f"只能取 {CONSTRAINT_KINDS}")
        if not str(c.get("text") or "").strip():
            err("形状", w + ".text", "约束内容不能为空")
        ids = ids_ok(c.get("fields"), w + ".fields")
        if conf_ok(c.get("confirmation", "proposal"), w + ".confirmation", CONFIRMATIONS) \
                and c.get("confirmation") == "data":
            if c.get("kind") == "unique":
                data_supports_unique(ids, w)
            elif c.get("kind") == "not_null":
                if not ids or any((dfields.get(i) or {}).get("null_rate") != 0 for i in ids):
                    err("等级不可升", w, "写了数据坐实，但数据证据里这些列的空值率不是 0")
            elif c.get("kind") == "reference":
                rels = de.get("relations") or []
                if not any(any(x.get("field_id") == i for x in rels) and x.get("orphan_cnt") == 0
                           for i in ids for x in rels):
                    err("等级不可升", w, "写了数据坐实，但数据证据里没有这些列『无孤儿行』的结论")
            else:
                err("等级不可升", w, "这类约束暂不支持数据坐实，请写 static 或 proposal")

    # ── 待裁决 ──
    for n, p in enumerate(card.get("pending") or []):
        w = f"pending[{n}]"
        if p.get("kind") not in PENDING_KINDS:
            err("枚举合法", w + ".kind", f"只能取 {PENDING_KINDS}")
        if not str(p.get("text") or "").strip():
            err("形状", w + ".text", "待裁决内容不能为空")
        ids_ok(p.get("fields"), w + ".fields")
    return errors


def card_status(card, pack: dict, errors: list = None) -> dict:
    """草稿 / 已验证：形式校验通过且必验项齐备才是已验证（定案由人，本版不算）。"""
    errors = validate_card(card, pack) if errors is None else errors
    ms = mandatory_status(pack)
    return {"valid": not errors, "error_count": len(errors), "mandatory": ms,
            "status": "verified" if (not errors and ms["verified"]) else "draft"}


# ═══════════════════════════════════════════════════════════════
# 渲染
# ═══════════════════════════════════════════════════════════════

def _c(label) -> str:
    return CONFIRMATION_LABELS.get(label, str(label or ""))


def _n(v) -> str:
    """计数显示成整数（数据证据里的数是 float 存的）。"""
    if v is None:
        return "未取到"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _yn(v) -> str:
    return {True: "是", False: "否", None: "未取到"}.get(v, str(v))


def _ev(items, limit: int = 3) -> str:
    items = [str(x) for x in (items or []) if x]
    return "；".join(items[:limit]) + ("…" if len(items) > limit else "")


def _names(by_id, ids, limit=12) -> str:
    names = [by_id[i]["name"] for i in (ids or []) if i in by_id]
    return ", ".join(names[:limit]) + (f" …（共 {len(names)} 列）" if len(names) > limit else "")


def render_manual(card: dict, pack: dict, round_no: int = 1) -> str:
    """资产说明书（语义视角）初稿，Markdown。内容取自卡，确认程度取自卡与数据证据。"""
    by_id = {f["id"]: f for f in pack["fields"]}
    fam = {f["id"]: f for f in pack["families"]}
    a = pack["asset"]
    st = card_status(card, pack)
    de = pack.get("data_evidence") or {}
    rt = card.get("row_type") or {}
    L = []
    L.append(f"# 资产说明书（语义视角·初稿）：{a['name']}")
    L.append("")
    check_note = "形式校验通过" if st["valid"] else f"形式校验未通过（{st['error_count']} 处）"
    L.append(f"> 状态：**{'已验证' if st['status'] == 'verified' else '草稿'}**｜第 {round_no} 轮｜"
             f"生成时间 {datetime.now().strftime('%Y-%m-%d %H:%M')}｜{check_note}")
    L.append("")
    L.append(f"**一句话**：{card.get('one_sentence', '')}")
    L.append("")
    L.append("## 抬头")
    L.append(f"- 目标表：`{a['target_full']}`" + (f"（{a['table_comment']}）" if a["table_comment"] else ""))
    L.append(f"- 归属：项目 {a['project_code'] or '未知'}｜业务责任人 {a['business_owner'] or '未知'}｜"
             f"分层 {a['layer'] or '未知'}")
    w = a["write"]
    sched = f"{a['schedule']['type']}（{a['schedule']['cron']}）" if a["schedule"] else "未知"
    L.append(f"- 写入：{w['label'] or '未知'}｜调度：{sched}")
    L.append("")
    L.append("## 事件或观测")
    L.append(f"- 一行是：**{ROW_TYPE_LABELS.get(rt.get('kind'), rt.get('kind'))}**｜时间口径：{rt.get('time_basis') or '未写'}"
             f"｜确认程度：{_c(rt.get('confirmation'))}")
    L.append(f"- 粒度键：{_names(by_id, rt.get('grain_fields'))}｜依据：{_ev(rt.get('evidence'))}")
    L.append("")
    L.append("## 对象")
    L.append("| 对象 | 这张表与它的关系 | 身份字段 | 确认程度 | 依据 |")
    L.append("|---|---|---|---|---|")
    for o in card.get("objects") or []:
        L.append(f"| {o.get('name')} | {OBJECT_RELATION_LABELS.get(o.get('relation'), o.get('relation'))} | "
                 f"{_names(by_id, o.get('identity_fields'))} | {_c(o.get('confirmation'))} | {_ev(o.get('evidence'))} |")
    L.append("")
    L.append("## 属性")
    L.append("| 名称 | 角色 | 定义 | 变化轴 | 覆盖的列 | 确认程度 |")
    L.append("|---|---|---|---|---|---|")
    order = {r: n for n, r in enumerate(ROLES)}
    for p in sorted(card.get("properties") or [], key=lambda x: order.get(x.get("role"), 99)):
        if p.get("family") and p["family"] in fam:
            f = fam[p["family"]]
            excl = set(p.get("exclude") or [])
            members = [i for i in f["member_ids"] if i not in excl]
            cover = f"族 {f['id']}（{len(members)} 列）：" + _names(by_id, members)
        else:
            cover = _names(by_id, p.get("fields"))
        L.append(f"| {p.get('name')} | {ROLE_LABELS.get(p.get('role'), p.get('role'))} | "
                 f"{p.get('definition') or '未写'} | {p.get('axis') or '—'} | {cover} | {_c(p.get('confirmation'))} |")
    if card.get("technical_fields"):
        L.append(f"| （技术列） | 技术 | 审计、批次、常量列，不进本体 | — | "
                 f"{_names(by_id, card['technical_fields'])} | 静态坐实 |")
    L.append("")
    L.append("## 关系")
    if card.get("relations"):
        L.append("| 指向 | 连接字段 | 基数 | 必有 | 确认程度 | 依据 |")
        L.append("|---|---|---|---|---|---|")
        for r in card["relations"]:
            mand = {True: "是", False: "否", "unknown": "未知"}.get(r.get("mandatory"), r.get("mandatory"))
            L.append(f"| {r.get('target_object')} | {_names(by_id, r.get('fields'))} | {r.get('cardinality')} | "
                     f"{mand} | {_c(r.get('confirmation'))} | {_ev(r.get('evidence'))} |")
    else:
        L.append("- 无")
    L.append("")
    L.append("## 枚举")
    if card.get("enums"):
        L.append("| 枚举 | 取值 | 依据 | 确认程度 |")
        L.append("|---|---|---|---|")
        for e in card["enums"]:
            vals = "、".join(f"{v.get('value')}={v.get('label')}" if v.get("label") and v.get("label") != v.get("value")
                             else str(v.get("value")) for v in e.get("values") or [])
            L.append(f"| {e.get('name')}（{_names(by_id, [e.get('field')])}） | {vals} | "
                     f"{ {'logic': '逻辑声明', 'data': '实际取值', 'both': '逻辑+实际'}.get(e.get('source'), '') } | "
                     f"{_c(e.get('confirmation'))} |")
    else:
        L.append("- 无")
    L.append("")
    L.append("## 约束")
    if card.get("constraints"):
        for c in card["constraints"]:
            L.append(f"- [{c.get('kind')}] {c.get('text')}（{_names(by_id, c.get('fields'))}）"
                     f"｜{_c(c.get('confirmation'))}｜依据：{_ev(c.get('evidence'))}")
    else:
        L.append("- 无")
    L.append("")
    L.append("## 证据与待裁决")
    L.append("### 数据验证")
    if de.get("rows") is None:
        L.append("- 尚未执行剖析脚本：以上判断全部只有静态证据")
    else:
        ms = st["mandatory"]
        L.append(f"- 范围 {de.get('scope') or '全表'}｜{_n(de.get('rows'))} 行｜"
                 f"必验项（全字段剖析 {'齐' if ms['profile'] else '缺'}、粒度 {'齐' if ms['grain'] else '缺'}）")
        for g in de.get("grain") or []:
            verdict = {True: "唯一成立", False: "有重复，不成立", None: "未取到"}[g.get("unique")]
            L.append(f"- 粒度 ({', '.join(g['names'])})：{_n(g.get('key_cnt'))} 个不同键 / "
                     f"{_n(de.get('rows'))} 行 → {verdict}")
        flags = field_flags(pack)
        dead = [by_id[i]["name"] for i, k in flags.items() if k == "all_null" and i in by_id]
        if dead:
            L.append(f"- 恒空列（属性不成立）：{', '.join(dead)}")
        for rel in de.get("relations") or []:
            L.append(f"- 引用 {rel.get('id')}（{rel.get('ref') or ''}）：孤儿行 {_n(rel.get('orphan_cnt'))}｜"
                     f"被引用键唯一：{_yn(rel.get('ref_key_unique'))}")
    L.append("")
    L.append("### 待裁决")
    if card.get("pending"):
        for p in card["pending"]:
            L.append(f"- [{PENDING_LABELS.get(p.get('kind'), p.get('kind'))}] {p.get('text')}"
                     + (f"（{_names(by_id, p.get('fields'))}）" if p.get("fields") else ""))
    else:
        L.append("- 无")
    L.append("")
    return "\n".join(L) + "\n"


def format_errors(errors: list) -> str:
    """校验错误清单（人读，带定位）。"""
    if not errors:
        return "形式校验通过"
    lines = [f"形式校验未通过：{len(errors)} 处"]
    for e in errors:
        lines.append(f"- [{e['rule']}] {e['where']}：{e['message']}")
    return "\n".join(lines)
