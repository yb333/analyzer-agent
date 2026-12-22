#!/usr/bin/env python3
"""ontology_card —— 本体卡（资产说明书·语义视角 的语义层；本体技能里「写」的这一侧）。

卡由**模型从头写**：怎么归族、每列是什么角色、一行是什么、关于哪个对象，都是模型的判断。
工具不替它搭架子，只做三件事：
    card_skeleton(pack)        一张空卡（只有资产名和空结构），省得手敲括号
    validate_card(card, pack)  形式校验（六条不变量），不改卡、只报带定位的错误
    render_manual(card, pack)  渲染成 Markdown 说明书初稿

六条不变量：
    守恒      每个字段恰好归一处：骨架（粒度键/对象身份/技术列，同一个桶）、某个族、或例外
    引用完整  所有 F/G 编号必须在证据包里真实存在
    等级不可升 模型只能写 proposal / static；写 data 必须有数据检查记录支撑（工具按原始
              数字判过的那条主张），且结论成立；「人定」不开放（定案由人，不由模型）
    枚举合法  角色/行类型/关系/基数/确认程度只能取约定值
    名实      枚举的每个取值必须能在逻辑声明或数据检查记下的实际取值里找到
    必验必验  状态从「草稿」升到「已验证」要求：有行数记录，且卡上声明的粒度键做过唯一性
              检查并成立（被数据否证时不算——模型应回头改粒度键）
   （裁决优先：人裁决过的条目模型不得改写——裁决记录是后续步骤，本版未开放）

Author: 院博
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from ontology_checks import (CHECK_LABELS, actual_values, field_flags, holds,
                            mandatory_status, unique_verdict)

CARD_SCHEMA_VERSION = "0.2"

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

_REQUIRED_TOP = ("schema_version", "asset", "one_sentence", "row_type", "objects", "properties")


# ═══════════════════════════════════════════════════════════════
# 结构说明与空骨架
# ═══════════════════════════════════════════════════════════════

def card_schema_doc() -> str:
    """卡的结构说明（markdown）——`--stage schema` 打印给模型看。"""
    roles = "、".join(f"{k}（{v}）" for k, v in ROLE_LABELS.items())
    confs = "、".join(f"{k}（{v}）" for k, v in CONFIRMATION_LABELS.items())
    return f"""# 本体卡结构（schema_version {CARD_SCHEMA_VERSION}）

一张资产一张卡，JSON 对象，由你从头写（`--stage prepare` 会落一份空骨架 `card_skeleton.json`，
另存为 `card.json` 再填）。顶层字段：

| 字段 | 必填 | 形态 | 说明 |
|---|---|---|---|
| schema_version | 是 | 字符串 | 固定 `"{CARD_SCHEMA_VERSION}"` |
| asset | 是 | 字符串 | 证据包 `asset.name`，原样填 |
| one_sentence | 是 | 字符串 | 一句话：这是关于「谁」的什么表，一行是什么 |
| row_type | 是 | 对象 | `kind`（{', '.join(ROW_TYPES)}）、`grain_fields`（粒度键的字段编号数组）、`time_basis`、`evidence`、`confirmation` |
| objects | 是 | 数组 | 每项：`name`、`relation`（{', '.join(OBJECT_RELATIONS)}）、`identity_fields`、`evidence`、`confirmation` |
| properties | 是 | 数组 | 归族写 `family`（族编号，可带 `exclude` 排除个别成员）；不成族的写 `fields`（字段编号数组，可一次写多列同角色的例外）；另填 `role`、`name`、`definition`、`axis`、`evidence`、`confirmation` |
| relations | 否 | 数组 | 每项：`target_object`、`fields`、`cardinality`（{', '.join(CARDINALITIES)}）、`mandatory`（true/false/"unknown"）、`evidence`、`confirmation` |
| enums | 否 | 数组 | 每项：`field`、`name`、`values`（`[{{"value":…, "label":…}}]`）、`basis`（判断依据字段编号数组）、`source`（{'/'.join(ENUM_SOURCES)}）、`confirmation` |
| constraints | 否 | 数组 | 每项：`kind`（{', '.join(CONSTRAINT_KINDS)}）、`text`、`fields`、`evidence`、`confirmation` |
| technical_fields | 否 | 数组 | 技术列（审计/批次/常量），字段编号 |
| pending | 否 | 数组 | 每项：`kind`（{', '.join(PENDING_KINDS)}）、`text`、`fields` |

- `role` 只能取：{roles}
- `confirmation` 只能取：{confs}。模型只能写 proposal / static；
  data 必须有一条工具判过、结论成立的数据检查支撑（见 `--stage checks`），否则校验会退回。
- 族：证据包里的族只是线索。你可以用（`family` 填族编号），也可以自己把几列归成一族——
  在卡里写 `fields` 并当作一个属性；守恒只要求每列恰好出现一次。
- 守恒：每个字段恰好归一处——骨架（粒度键 / 对象身份 / 技术列，这三者算同一个桶，可以互相重叠）、
  某个族、或例外（properties 里的 fields）。
- 名实：枚举的每个取值必须能在逻辑声明（CASE 的结果取值）或数据检查记下的实际取值里找到。
"""


def card_skeleton(pack: dict) -> dict:
    """一张空卡：只有资产名和空结构，不含任何判断。"""
    return {
        "schema_version": CARD_SCHEMA_VERSION,
        "asset": pack["asset"]["name"],
        "one_sentence": "",
        "row_type": {"kind": "unknown", "grain_fields": [], "time_basis": "",
                     "evidence": [], "confirmation": "proposal"},
        "objects": [],
        "properties": [],
        "relations": [],
        "enums": [],
        "constraints": [],
        "technical_fields": [],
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
    skeleton, place = set(), {}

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

    def conf_ok(c, where):
        if c not in CONFIRMATIONS:
            err("枚举合法", where, f"确认程度 {c!r} 不在允许值 {CONFIRMATIONS} 内"
                                 + ("；定案由人，模型不能写" if c == "human" else ""))
            return False
        return True

    def data_unique(ids, where):
        """「这组列唯一」有没有数据支撑：做过 unique 检查且成立。"""
        uv = unique_verdict(pack, ids)
        if uv is True:
            return True
        if uv is False:
            err("等级不可升", where, "写了数据坐实，但唯一性检查的结论是「不唯一」（被数据否证，请改粒度键或写进待裁决）")
        else:
            err("等级不可升", where, "写了数据坐实，但没有这组列的唯一性检查记录（--stage log --check unique）")
        return False

    def data_holds(check, ids, where, what):
        if holds(pack, check, ids):
            return True
        err("等级不可升", where, f"写了数据坐实，但没有这组列「{what}」成立的数据检查记录")
        return False

    if card.get("asset") != pack["asset"]["name"]:
        err("引用完整", "asset",
            f"asset 必须是证据包里的 {pack['asset']['name']!r}，现在是 {card.get('asset')!r}")
    if not str(card.get("one_sentence") or "").strip():
        err("形状", "one_sentence", "一句话不能为空")

    # ── 行类型与粒度 ──
    rt = card.get("row_type") or {}
    if rt.get("kind") not in ROW_TYPES:
        err("枚举合法", "row_type.kind", f"只能取 {ROW_TYPES}")
    grain = ids_ok(rt.get("grain_fields"), "row_type.grain_fields")
    if not grain:
        err("形状", "row_type.grain_fields", "粒度字段不能为空")
    skeleton.update(grain)
    if conf_ok(rt.get("confirmation"), "row_type.confirmation") and rt.get("confirmation") == "data":
        data_unique(grain, "row_type")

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
        if not ids:
            err("形状", w + ".identity_fields", "对象身份字段不能为空")
        skeleton.update(ids)
        if conf_ok(o.get("confirmation"), w + ".confirmation") and o.get("confirmation") == "data":
            # 观测/事件表里对象身份每天重复是正常的：身份是粒度键的一部分，粒度键唯一
            # 即「每个时间切片内身份唯一」；粒度键被数据否证时身份同样不成立
            names, grain_names = set(names_of(ids)), set(names_of(grain))
            via_grain = rt.get("kind") in ("observation", "event") and names < grain_names
            if via_grain and unique_verdict(pack, grain) is True:
                pass
            elif via_grain and unique_verdict(pack, grain) is False:
                err("等级不可升", w, "写了数据坐实，但「身份 + 时间」（即粒度键）的唯一性被数据否证，"
                                   "每个时间切片内身份也就不成立")
            else:
                data_unique(ids, w)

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
            err("形状", w + ".name", "属性名不能为空（族的业务名，或这组字段的业务名）")
        c = p.get("confirmation", "proposal")
        if c not in ("proposal", "static"):
            err("等级不可升", w + ".confirmation",
                "属性的确认程度只能写 proposal / static（数据坐实由枚举和约束承载）")
        if has_fam:
            f = fam.get(p.get("family"))
            if not f:
                err("引用完整", w + ".family", f"族 {p.get('family')} 不在证据包的族候选里（可以改用 fields 自行归族）")
                continue
            excl = set(ids_ok(p.get("exclude"), w + ".exclude"))
            members = [i for i in f["member_ids"] if i not in excl]
        else:
            members = ids_ok(p.get("fields"), w + ".fields")
            if not members:
                err("形状", w + ".fields", "字段清单不能为空")
        for i in members:
            place.setdefault(i, []).append(f"属性「{p.get('name')}」")

    for i in ids_ok(card.get("technical_fields"), "technical_fields"):
        skeleton.add(i)

    # ── 守恒 ──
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
        if conf_ok(r.get("confirmation", "proposal"), w + ".confirmation") and r.get("confirmation") == "data":
            if not any(holds(pack, "ref_integrity", [i]) for i in ids):
                data_holds("ref_integrity", ids, w, "引用完整")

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
            actual |= {str(v) for v in actual_values(pack, b)}
        for v in values:
            val = str((v or {}).get("value"))
            if val not in declared and val not in actual:
                err("名实", w, f"枚举取值 {val!r} 既不在逻辑声明的结果取值里，也不在数据检查记下的实际取值里——没有依据")

    # ── 约束 ──
    for n, c in enumerate(card.get("constraints") or []):
        w = f"constraints[{n}]"
        if c.get("kind") not in CONSTRAINT_KINDS:
            err("枚举合法", w + ".kind", f"只能取 {CONSTRAINT_KINDS}")
        if not str(c.get("text") or "").strip():
            err("形状", w + ".text", "约束内容不能为空")
        ids = ids_ok(c.get("fields"), w + ".fields")
        if conf_ok(c.get("confirmation", "proposal"), w + ".confirmation") and c.get("confirmation") == "data":
            if c.get("kind") == "unique":
                data_unique(ids, w)
            elif c.get("kind") == "not_null":
                if not all(holds(pack, "not_null", [i]) for i in ids):
                    data_holds("not_null", ids, w, "非空")
            elif c.get("kind") == "reference":
                if not any(holds(pack, "ref_integrity", [i]) for i in ids):
                    data_holds("ref_integrity", ids, w, "引用完整")
            else:
                err("等级不可升", w, "这类约束暂不支持数据坐实（可把重算比对记成 other 留证），请写 static 或 proposal")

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
    """草稿 / 已验证：形式校验通过、且必验门（行数 + 所声明粒度键的唯一性检查成立）齐备才是已验证。"""
    errors = validate_card(card, pack) if errors is None else errors
    grain = (card.get("row_type") or {}).get("grain_fields") or [] if isinstance(card, dict) else []
    ms = mandatory_status(pack, grain)
    return {"valid": not errors, "error_count": len(errors), "mandatory": ms,
            "status": "verified" if (not errors and ms["verified"]) else "draft"}


# ═══════════════════════════════════════════════════════════════
# 渲染
# ═══════════════════════════════════════════════════════════════

def _c(label) -> str:
    return CONFIRMATION_LABELS.get(label, str(label or ""))


def _n(v) -> str:
    if v is None:
        return "未取到"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _ev(items, limit: int = 3) -> str:
    items = [str(x) for x in (items or []) if x]
    return "；".join(items[:limit]) + ("…" if len(items) > limit else "")


def _names(by_id, ids, limit=12) -> str:
    names = [by_id[i]["name"] for i in (ids or []) if i in by_id]
    return ", ".join(names[:limit]) + (f" …（共 {len(names)} 列）" if len(names) > limit else "")


def render_manual(card: dict, pack: dict, round_no: int = 1) -> str:
    """资产说明书（语义视角）初稿，Markdown。"""
    by_id = {f["id"]: f for f in pack["fields"]}
    fam = {f["id"]: f for f in pack["families"]}
    a = pack["asset"]
    st = card_status(card, pack)
    de = pack.get("data_evidence") or {}
    rt = card.get("row_type") or {}
    L = [f"# 资产说明书（语义视角·初稿）：{a['name']}", ""]
    check_note = "形式校验通过" if st["valid"] else f"形式校验未通过（{st['error_count']} 处）"
    L.append(f"> 状态：**{'已验证' if st['status'] == 'verified' else '草稿'}**｜第 {round_no} 轮｜"
             f"生成时间 {datetime.now().strftime('%Y-%m-%d %H:%M')}｜{check_note}")
    L += ["", f"**一句话**：{card.get('one_sentence', '')}", "", "## 抬头"]
    L.append(f"- 目标表：`{a['target_full']}`" + (f"（{a['table_comment']}）" if a["table_comment"] else ""))
    L.append(f"- 归属：项目 {a['project_code'] or '未知'}｜业务责任人 {a['business_owner'] or '未知'}｜"
             f"分层 {a['layer'] or '未知'}")
    sched = f"{a['schedule']['type']}（{a['schedule']['cron']}）" if a.get("schedule") else "未知"
    L.append(f"- 写入：{a['write']['label'] or '未知'}｜调度：{sched}")
    L += ["", "## 事件或观测"]
    L.append(f"- 一行是：**{ROW_TYPE_LABELS.get(rt.get('kind'), rt.get('kind'))}**｜"
             f"时间口径：{rt.get('time_basis') or '未写'}｜确认程度：{_c(rt.get('confirmation'))}")
    L.append(f"- 粒度键：{_names(by_id, rt.get('grain_fields'))}｜依据：{_ev(rt.get('evidence'))}")
    L += ["", "## 对象", "| 对象 | 这张表与它的关系 | 身份字段 | 确认程度 | 依据 |", "|---|---|---|---|---|"]
    for o in card.get("objects") or []:
        L.append(f"| {o.get('name')} | {OBJECT_RELATION_LABELS.get(o.get('relation'), o.get('relation'))} | "
                 f"{_names(by_id, o.get('identity_fields'))} | {_c(o.get('confirmation'))} | {_ev(o.get('evidence'))} |")
    L += ["", "## 属性", "| 名称 | 角色 | 定义 | 变化轴 | 覆盖的列 | 确认程度 |", "|---|---|---|---|---|---|"]
    order = {r: n for n, r in enumerate(ROLES)}
    for p in sorted(card.get("properties") or [], key=lambda x: order.get(x.get("role"), 99)):
        if p.get("family") and p["family"] in fam:
            excl = set(p.get("exclude") or [])
            members = [i for i in fam[p["family"]]["member_ids"] if i not in excl]
            cover = f"族 {p['family']}（{len(members)} 列）：" + _names(by_id, members)
        else:
            ids = p.get("fields") or []
            cover = _names(by_id, ids) + (f"（共 {len(ids)} 列）" if len(ids) > 12 else "")
        L.append(f"| {p.get('name')} | {ROLE_LABELS.get(p.get('role'), p.get('role'))} | "
                 f"{p.get('definition') or '未写'} | {p.get('axis') or '—'} | {cover} | {_c(p.get('confirmation'))} |")
    if card.get("technical_fields"):
        L.append(f"| （技术列） | 技术 | 审计、批次、常量列，不进本体 | — | "
                 f"{_names(by_id, card['technical_fields'])} | 静态坐实 |")
    L += ["", "## 关系"]
    if card.get("relations"):
        L += ["| 指向 | 连接字段 | 基数 | 必有 | 确认程度 | 依据 |", "|---|---|---|---|---|---|"]
        for r in card["relations"]:
            mand = {True: "是", False: "否", "unknown": "未知"}.get(r.get("mandatory"), r.get("mandatory"))
            L.append(f"| {r.get('target_object')} | {_names(by_id, r.get('fields'))} | {r.get('cardinality')} | "
                     f"{mand} | {_c(r.get('confirmation'))} | {_ev(r.get('evidence'))} |")
    else:
        L.append("- 无")
    L += ["", "## 枚举"]
    if card.get("enums"):
        L += ["| 枚举 | 取值 | 依据 | 确认程度 |", "|---|---|---|---|"]
        src_label = {"logic": "逻辑声明", "data": "实际取值", "both": "逻辑 + 实际"}
        for e in card["enums"]:
            vals = "、".join(
                f"{v.get('value')}={v.get('label')}" if v.get("label") and v.get("label") != v.get("value")
                else str(v.get("value")) for v in e.get("values") or [])
            L.append(f"| {e.get('name')}（{_names(by_id, [e.get('field')])}） | {vals} | "
                     f"{src_label.get(e.get('source'), '')} | {_c(e.get('confirmation'))} |")
    else:
        L.append("- 无")
    L += ["", "## 约束"]
    if card.get("constraints"):
        for c in card["constraints"]:
            L.append(f"- [{c.get('kind')}] {c.get('text')}（{_names(by_id, c.get('fields'))}）"
                     f"｜{_c(c.get('confirmation'))}｜依据：{_ev(c.get('evidence'))}")
    else:
        L.append("- 无")
    L += ["", "## 证据与待裁决", "### 数据检查"]
    checks = de.get("checks") or []
    if not checks:
        L.append("- 尚未记录任何数据检查：以上判断全部只有静态证据")
    else:
        ms = st["mandatory"]
        grain_text = {True: "唯一成立", False: "被数据否证", None: "未检查"}[ms["grain_unique"]]
        L.append(f"- 共 {len(checks)} 笔检查｜行数 {_n(de.get('rows'))}｜所声明粒度键 {grain_text}｜"
                 f"状态 {'已验证' if ms['verified'] else '未验证'}")
        for c in checks:
            v = c.get("verdict") or {}
            if c["check"] == "unique":
                verdict = {True: "成立", False: "不成立", None: "判不了"}[v.get("unique")]
                verdict += f"（{_n(v.get('key_cnt'))} 个不同键 / {_n(v.get('row_cnt'))} 行）"
            elif "holds" in v:
                verdict = {True: "成立", False: "不成立", None: "判不了"}[v.get("holds")]
            elif c["check"] == "values":
                verdict = "取值 " + "、".join(str(x) for x in v.get("values") or [])
            elif c["check"] == "profile":
                verdict = f"画像 {_n(v.get('columns_profiled'))} 个列指标"
            elif c["check"] == "row_count":
                verdict = f"{_n(v.get('row_cnt'))} 行"
            else:
                verdict = "留证"
            L.append(f"- {c['id']} {CHECK_LABELS.get(c['check'], c['check'])}"
                     + (f"（{_names(by_id, c.get('fields'))}）" if c.get("fields") else "")
                     + f"：{c.get('purpose') or '—'} → {verdict}")
        flags = field_flags(pack)
        dead = [by_id[i]["name"] for i, k in flags.items() if k == "all_null" and i in by_id]
        if dead:
            L.append(f"- 基础画像里恒空的列：{', '.join(dead)}")
    L += ["", "### 待裁决"]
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
