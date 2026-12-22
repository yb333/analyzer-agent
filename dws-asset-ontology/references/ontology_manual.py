#!/usr/bin/env python3
"""ontology_manual —— 资产说明书的结构化内容（manual.json）：空骨架、形式校验、状态、渲染。

说明书由**模型从头写**：一行是什么、取数规则、每列是什么含义、度量口径，都是模型的判断。
工具不替它搭架子，只做四件事：
    manual_skeleton(dossier)      一张空骨架（只有资产名和空结构），省得手敲括号
    validate_manual(m, dossier)   形式校验（六条不变量），不改内容、只报带定位的错误
    materialize(m, dossier)       补全逐列明细（模型只写族，逐列事实由工具从知识草稿拼上）
    render_manual(m, dossier)     渲染成 Markdown 说明书（与 asset_report.html 同级）

结构（schema 1.0，五个要素 + 矛盾 + 背景）：
    row           一行是什么：一句话、关于谁、类型、粒度键、时间口径、更新频率
    access_rules  取数规则：必带条件及原因、分区与取数范围、新鲜度、计数加总的注意点
    catalog       列目录：按族（业务名、同义说法、含义、角色、成员列、变化轴、单位…）
    metrics       度量口径：度量（定义、算法模板、过滤、时间窗、可加性）、枚举、分类规则
    conflicts     矛盾：只有矛盾才提醒，每条带依据（没有"待确认清单"）
    background    背景资料：建设背景、设计思路等，记下用在了哪条信息上

每条信息都带依据（evidence）和确认程度（proposal 提议 / static 静态坐实 / data 数据坐实）。

六条不变量：
    形状      必需的字段、枚举取值、族编号不重复
    守恒      每一列恰好属于一个族
    引用完整  所有 F/P 编号必须真实存在；度量的列必须在它所属的族里
    等级不可升 模型只能写 proposal / static；写 data 必须有工具判过、结论成立的检查记录支撑
    名实      枚举取值必须能在表达式原文或数据检查记下的实际取值里找到；必带条件必须提到它所列的列
    必验门    状态升到"已验证"要求有行数记录，且粒度键做过唯一性检查并成立
   （定案由人：human 不开放）

Author: 院博
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from ontology_checks import (CHECK_LABELS, actual_values, field_flags, holds,
                             mandatory_status, unique_verdict)
from ontology_view import LINEAGE_LABELS

MANUAL_SCHEMA_VERSION = "1.0"

ROLES = ("identity", "measure", "category", "flag", "time", "technical", "descriptive")
ROLE_LABELS = {"identity": "标识", "measure": "度量", "category": "分类", "flag": "标志",
               "time": "时间", "technical": "技术", "descriptive": "描述"}
ROW_KINDS = ("object", "event", "observation", "unknown")
ROW_KIND_LABELS = {"object": "对象当前态", "event": "事件", "observation": "观测",
                   "unknown": "未定（证据不足）"}
CONFIRMATIONS = ("proposal", "static", "data")
CONFIRMATION_LABELS = {"proposal": "提议", "static": "静态坐实", "data": "数据坐实"}
ENUM_SOURCES = ("logic", "data", "both")
CONFLICT_KINDS = ("name_vs_logic", "logic_vs_data", "background_vs_logic",
                  "declaration_vs_data", "inner_conflict", "other")
CONFLICT_LABELS = {"name_vs_logic": "名字与逻辑不符", "logic_vs_data": "逻辑与数据不符",
                   "background_vs_logic": "背景资料与逻辑不符",
                   "declaration_vs_data": "声明与数据不符", "inner_conflict": "资产内部不一致",
                   "other": "其他矛盾"}
ADDITIVE = ("yes", "no", "unknown")
ADDITIVE_LABELS = {"yes": "跨时间可加", "no": "跨时间不可加", "unknown": "跨时间可加性未知"}

_REQUIRED_TOP = ("schema_version", "asset", "row", "access_rules", "catalog", "metrics", "conflicts")


# ═══════════════════════════════════════════════════════════════
# 结构说明与空骨架
# ═══════════════════════════════════════════════════════════════

def manual_schema_doc() -> str:
    """说明书的结构说明（markdown）——`--stage schema` 打印给模型看。"""
    return f"""# 资产说明书结构（schema_version {MANUAL_SCHEMA_VERSION}）

一张资产一份说明书，JSON 对象，由你从头写（`prepare` 阶段会落一份空骨架 `manual_skeleton.json`，
另存为 `manual.json` 再填）。每条信息都带 `evidence`（依据：指向概要/列详情里的事实、数据检查编号、
背景资料名）和 `confirmation`（`proposal` / `static`；`data` 必须有工具判过、结论成立的检查支撑）。

| 顶层字段 | 必填 | 形态 | 说明 |
|---|---|---|---|
| schema_version | 是 | 字符串 | 固定 `"{MANUAL_SCHEMA_VERSION}"` |
| asset | 是 | 字符串 | 资产目录名（概要抬头里的名字），原样填 |
| background | 否 | 数组 | 每项：`source`（资料名）、`readable`（true/false）、`used_for`（用在了哪些信息上） |
| row | 是 | 对象 | 一行是什么：`one_sentence`、`subject`（关于谁）、`kind`（{'/'.join(ROW_KINDS)}）、`grain_fields`（粒度键的字段编号）、`time_basis`、`update_frequency`、`evidence`、`confirmation` |
| access_rules | 是 | 对象 | 取数规则：`must_filters`［每项 `condition`、`why`、`fields`、`evidence`］、`partition`（`column`、`how_to_pick_latest`、`data_range`、`evidence`）、`freshness`、`counting_notes`、`evidence` |
| catalog | 是 | 对象 | `groups`［每项：`id`（P01…）、`name`、`aliases`、`meaning`、`role`、`fields`、`axis`、`unit`、`nullable_meaning`、`evidence`、`confirmation`］ |
| metrics | 是 | 对象 | `measures`［`name`、`group`、`fields`、`definition`、`template`、`filters`、`time_window`、`additive`{{`time`,`dimension`,`note`}}、`unit`、`evidence`、`confirmation`］、`enums`［`field`、`name`、`values`[{{`value`,`label`}}]、`basis`、`source`、`evidence`、`confirmation`］、`rules`［`name`、`fields`、`text`、`template`、`evidence`］ |
| conflicts | 是 | 数组 | 每项：`kind`（{'/'.join(CONFLICT_KINDS)}）、`text`、`fields`、`evidence`。**只放矛盾**：事实之间对不上才提醒 |

- `role` 只能取：{'、'.join(f'{k}（{v}）' for k, v in ROLE_LABELS.items())}
- 族（`catalog.groups`）：**每一列恰好属于一个族**，包括粒度键和技术列（技术列单独成族，role=technical）。
  族候选只是线索：核对过的照用（成员列照抄），也可以自己把几列归成一族。逐列明细不用你写，工具会补。
- 度量（`metrics.measures`）挂在某个族上，`fields` 必须是这个族的成员。
- 枚举取值要有依据：取值必须能在这些列的表达式原文里找到，或在数据检查记下的实际取值里找到。
- 必带条件（`must_filters`）要落到列上：`condition` 原文里必须出现 `fields` 里至少一列的名字。
- 矛盾（`conflicts`）：逻辑与数据对不上、名字与逻辑对不上、背景资料与逻辑对不上、DDL/质量规则的声明
  与数据对不上、资产内部不一致。没有矛盾就留空数组。**没有"待确认清单"**——输入的事实是稳定的，
  产出就是确定的。
"""


def manual_skeleton(dossier: dict) -> dict:
    """一份空说明书：只有资产名和空结构，不含任何判断。"""
    return {
        "schema_version": MANUAL_SCHEMA_VERSION,
        "asset": dossier["asset"]["name"],
        "background": [],
        "row": {"one_sentence": "", "subject": "", "kind": "unknown", "grain_fields": [],
                "time_basis": "", "update_frequency": "", "evidence": [], "confirmation": "proposal"},
        "access_rules": {"must_filters": [],
                         "partition": {"column": "", "how_to_pick_latest": "", "data_range": "",
                                       "evidence": []},
                         "freshness": "", "counting_notes": "", "evidence": []},
        "catalog": {"groups": []},
        "metrics": {"measures": [], "enums": [], "rules": []},
        "conflicts": [],
    }


def load_manual(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save_manual(manual: dict, path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(manual, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


# ═══════════════════════════════════════════════════════════════
# 形式校验
# ═══════════════════════════════════════════════════════════════

def _logic_texts(dossier: dict, ids) -> str:
    """这些列的表达式原文（拼成一段小写文本，供取值落地检查）。"""
    by = {f["id"]: f for f in dossier["fields"]}
    return "\n".join(e for i in ids if i in by for e in by[i]["expressions_by_step"].values()).lower()


def _literal_in(value: str, text: str) -> bool:
    """取值是否作为字面量出现在表达式原文里：带引号的字符串，或独立的数字。不看大小写。"""
    import re
    v, low = str(value).strip(), str(text).lower()
    if not v:
        return False
    vl = v.lower()
    if f"'{vl}'" in low or f'"{vl}"' in low:
        return True
    return re.fullmatch(r"[\w.+-]+", vl) is not None and \
        re.search(r"(?<![\w.])" + re.escape(vl) + r"(?![\w.])", low) is not None


def validate_manual(manual, dossier: dict) -> list:
    """六条不变量。返回 [{rule, where, message}]；空列表=通过。只读，不改说明书。"""
    errors = []

    def err(rule, where, message):
        errors.append({"rule": rule, "where": where, "message": message})

    if not isinstance(manual, dict):
        err("形状", "$", "说明书必须是 JSON 对象")
        return errors
    for key in _REQUIRED_TOP:
        if key not in manual:
            err("形状", key, f"缺少必需的顶层字段 {key}")
    if errors:
        return errors

    by = {f["id"]: f for f in dossier["fields"]}

    def ids_ok(ids, where):
        out = []
        for i in ids or []:
            if i not in by:
                err("引用完整", where, f"字段编号 {i} 不存在（列的编号见 `--stage fields`）")
            elif i not in out:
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
        uv = unique_verdict(dossier, ids)
        if uv is True:
            return True
        if uv is False:
            err("等级不可升", where, "写了数据坐实，但唯一性检查的结论是「不唯一」（与数据矛盾，请写进 conflicts 并修正判断）")
        else:
            err("等级不可升", where, "写了数据坐实，但没有这组列的唯一性检查记录（--stage log --check unique）")
        return False

    if manual.get("asset") != dossier["asset"]["name"]:
        err("引用完整", "asset",
            f"asset 必须是资产目录名 {dossier['asset']['name']!r}，现在是 {manual.get('asset')!r}")

    # ── 一行是什么 ──
    row = manual.get("row") or {}
    if not str(row.get("one_sentence") or "").strip():
        err("形状", "row.one_sentence", "一句话不能为空")
    if not str(row.get("subject") or "").strip():
        err("形状", "row.subject", "要写明关于哪个业务对象")
    if row.get("kind") not in ROW_KINDS:
        err("枚举合法", "row.kind", f"只能取 {ROW_KINDS}")
    grain = ids_ok(row.get("grain_fields"), "row.grain_fields")
    if not grain:
        err("形状", "row.grain_fields", "粒度键不能为空")
    if conf_ok(row.get("confirmation"), "row.confirmation") and row.get("confirmation") == "data":
        data_unique(grain, "row")

    # ── 取数规则 ──
    ar = manual.get("access_rules") or {}
    for n, fl in enumerate(ar.get("must_filters") or []):
        w = f"access_rules.must_filters[{n}]"
        cond = str(fl.get("condition") or "").strip()
        if not cond:
            err("形状", w + ".condition", "必带条件不能为空")
        if not str(fl.get("why") or "").strip():
            err("形状", w + ".why", "要说明这条条件为什么必带")
        fids = ids_ok(fl.get("fields"), w + ".fields")
        if not fids:
            err("形状", w + ".fields", "必带条件要写明涉及哪些列")
        elif cond and not any(by[i]["name"] in cond.lower() for i in fids):
            err("名实", w, f"条件原文 {cond!r} 里没有出现所列的任何一列——条件与列对不上")
    part = ar.get("partition") or {}
    if part.get("column"):
        pid = ids_ok([part["column"]], "access_rules.partition.column")
        if pid and dossier["constraints"]["ddl_present"] and not by[pid[0]]["is_partition"]:
            err("名实", "access_rules.partition.column",
                f"{by[pid[0]]['name']} 不是 DDL 声明的分区列")

    # ── 列目录（按族）──
    groups = (manual.get("catalog") or {}).get("groups")
    if not isinstance(groups, list):
        err("形状", "catalog.groups", "必须是数组")
        groups = []
    place, group_ids = {}, set()
    for n, g in enumerate(groups):
        w = f"catalog.groups[{n}]"
        if not isinstance(g, dict):
            err("形状", w, "必须是对象")
            continue
        gid = str(g.get("id") or "").strip()
        if not gid:
            err("形状", w + ".id", "族的编号不能为空（如 P01）")
        elif gid in group_ids:
            err("引用完整", w + ".id", f"族编号 {gid} 重复")
        group_ids.add(gid)
        if g.get("role") not in ROLES:
            err("枚举合法", w + ".role", f"只能取 {ROLES}")
        if not str(g.get("name") or "").strip():
            err("形状", w + ".name", "族的业务名不能为空")
        if g.get("role") != "technical" and not str(g.get("meaning") or "").strip():
            err("形状", w + ".meaning", "要写这一族的含义")
        c = g.get("confirmation", "proposal")
        if c not in ("proposal", "static"):
            err("等级不可升", w + ".confirmation",
                "族的确认程度只能写 proposal / static（数据坐实由度量、枚举承载）")
        members = ids_ok(g.get("fields"), w + ".fields")
        if not members:
            err("形状", w + ".fields", "族的字段清单不能为空")
        for i in members:
            place.setdefault(i, []).append(f"族「{g.get('name')}」")

    # 守恒：每一列恰好属于一个族
    for f in dossier["fields"]:
        spots = place.get(f["id"], [])
        label = f"{f['id']} {f['name']}（{f['comment'] or '无中文名'}）"
        if not spots:
            err("守恒", f["id"], f"列 {label} 没有归进任何族")
        elif len(spots) > 1:
            err("守恒", f["id"], f"列 {label} 重复归属：{'；'.join(spots)}")

    # ── 度量口径 ──
    metrics = manual.get("metrics") or {}
    group_fields = {g.get("id"): set(ids_ok(g.get("fields"), f"catalog.groups[{n}].fields"))
                    for n, g in enumerate(groups) if isinstance(g, dict)}
    for n, m in enumerate(metrics.get("measures") or []):
        w = f"metrics.measures[{n}]"
        if not str(m.get("name") or "").strip():
            err("形状", w + ".name", "度量名不能为空")
        if m.get("group") not in group_fields:
            err("引用完整", w + ".group", f"度量要挂在某个族上（group 填族编号），{m.get('group')!r} 不是已定义的族")
        fids = ids_ok(m.get("fields"), w + ".fields")
        if not fids:
            err("形状", w + ".fields", "度量要写明涉及哪些列")
        elif m.get("group") in group_fields and not set(fids) <= group_fields[m["group"]]:
            err("引用完整", w + ".fields", f"度量的列必须在它所属的族 {m['group']} 里")
        additive = m.get("additive")
        if not isinstance(additive, dict) or additive.get("time") not in ADDITIVE:
            err("枚举合法", w + ".additive", f"要写 additive{{time, dimension, note}}，time 只能取 {ADDITIVE}")
        if not str(m.get("definition") or "").strip():
            err("形状", w + ".definition", "度量的定义不能为空")
        if conf_ok(m.get("confirmation"), w + ".confirmation") and m.get("confirmation") == "data":
            # 「按定义重算与存量一致」有没有数据支撑
            if not (holds(dossier, "recompute", fids) or any(holds(dossier, "recompute", [i]) for i in fids)):
                err("等级不可升", w, "写了数据坐实，但没有这组列「重算比对」成立的数据检查记录")
    for n, e in enumerate(metrics.get("enums") or []):
        w = f"metrics.enums[{n}]"
        fid = (ids_ok([e.get("field")], w + ".field") or [None])[0]
        if e.get("source") not in ENUM_SOURCES:
            err("枚举合法", w + ".source", f"只能取 {ENUM_SOURCES}")
        values = e.get("values")
        if not isinstance(values, list) or not values:
            err("形状", w + ".values", "枚举取值不能为空")
            continue
        if fid is None:
            continue
        basis = [fid] + ids_ok(e.get("basis"), w + ".basis")
        logic, actual = _logic_texts(dossier, basis), set()
        for b in basis:
            actual |= {str(v) for v in actual_values(dossier, b)}
        for v in values:
            val = str((v or {}).get("value"))
            if not _literal_in(val, logic) and val not in actual:
                err("名实", w, f"枚举取值 {val!r} 在这些列的表达式原文里找不到，也不在数据检查记下的实际取值里——没有依据")
        if e.get("confirmation") == "data" and not any(actual_values(dossier, b) for b in basis):
            err("等级不可升", w, "写了数据坐实，但这些列没有记过实际取值的检查")
    for n, r in enumerate(metrics.get("rules") or []):
        w = f"metrics.rules[{n}]"
        if not str(r.get("name") or "").strip():
            err("形状", w + ".name", "规则名不能为空")
        if not str(r.get("text") or "").strip():
            err("形状", w + ".text", "规则内容不能为空")
        if not ids_ok(r.get("fields"), w + ".fields"):
            err("形状", w + ".fields", "规则要写明涉及哪些列")

    # ── 矛盾（只有矛盾；每条带依据）──
    for n, c in enumerate(manual.get("conflicts") or []):
        w = f"conflicts[{n}]"
        if c.get("kind") not in CONFLICT_KINDS:
            err("枚举合法", w + ".kind", f"只能取 {CONFLICT_KINDS}")
        if not str(c.get("text") or "").strip():
            err("形状", w + ".text", "矛盾内容不能为空")
        ids_ok(c.get("fields"), w + ".fields")
        if not [x for x in (c.get("evidence") or []) if str(x).strip()]:
            err("形状", w + ".evidence", "矛盾要带依据：哪两件事对不上、各自从哪看到")
    return errors


def manual_status(manual, dossier: dict, errors: list = None) -> dict:
    """草稿 / 已验证：形式校验通过、且必验门（行数 + 所声明粒度键的唯一性检查成立）齐备才是已验证。"""
    errors = validate_manual(manual, dossier) if errors is None else errors
    row = manual.get("row") or {} if isinstance(manual, dict) else {}
    grain = row.get("grain_fields") or []
    ms = mandatory_status(dossier, grain)
    return {"valid": not errors, "error_count": len(errors), "mandatory": ms,
            "status": "verified" if (not errors and ms["verified"]) else "draft"}


# ═══════════════════════════════════════════════════════════════
# 补全逐列明细 + 渲染
# ═══════════════════════════════════════════════════════════════

def materialize(manual: dict, dossier: dict) -> dict:
    """说明书的全量结构化内容：模型写的部分 + 工具补的逐列明细与数据检查。"""
    groups = (manual.get("catalog") or {}).get("groups") or []
    group_of = {i: g for g in groups for i in (g.get("fields") or [])}
    de = dossier.get("data_evidence") or {}
    de_fields = de.get("fields") or {}
    columns = []
    for f in dossier["fields"]:
        g = group_of.get(f["id"]) or {}
        fe = de_fields.get(f["id"]) or {}
        columns.append({
            "id": f["id"], "name": f["name"], "comment": f["comment"], "type": f["type"],
            "group": g.get("id", ""), "group_name": g.get("name", ""), "role": g.get("role", ""),
            "lineage_kind": f["lineage_kind"], "defined_at": f["defined_at"],
            "transform_type": f["transform_type"],
            "origin": [{"table": p["table"], "field": p["field"]} for p in f["physical_sources"]],
            "expressions": f["expressions_by_step"],
            "nullable": f["nullable"], "is_pk": f["is_pk"], "is_unique": f["is_unique"],
            "is_partition": f["is_partition"], "is_distribute": f["is_distribute"],
            "data": {k: fe[k] for k in ("notnull", "distinct", "min", "max", "null_rate", "top_values")
                     if k in fe},
        })
    by = {f["id"]: f for f in dossier["fields"]}
    checks = [{"id": c["id"], "check": c["check"],
               "fields": [by[i]["name"] for i in c.get("fields") or [] if i in by],
               "purpose": c.get("purpose", ""), "verdict": c.get("verdict") or {}}
              for c in de.get("checks") or []]
    status = manual_status(manual, dossier)["status"]
    out = dict(manual)
    out["catalog"] = {"groups": groups, "columns": columns}
    out["draft_analysis_time"] = dossier.get("provenance", {}).get("analysis_time", "")
    out["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    out["status"] = status
    out["rows"] = de.get("rows")
    out["data_checks"] = checks
    return out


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


def _names(by, ids, limit=12) -> str:
    names = [by[i]["name"] for i in (ids or []) if i in by]
    return ", ".join(names[:limit]) + (f" …（共 {len(names)} 列）" if len(names) > limit else "")


def _cell(text) -> str:
    """表格单元格：竖线与换行转义。"""
    return str(text if text is not None else "").replace("|", "｜").replace("\n", " ")


def render_manual(manual: dict, dossier: dict, round_no: int = 1) -> str:
    """资产说明书，Markdown。与 asset_manual.json（结构化全量内容）同源。"""
    by = {f["id"]: f for f in dossier["fields"]}
    full = materialize(manual, dossier)
    a = dossier["asset"]
    st = manual_status(manual, dossier)
    row = manual.get("row") or {}
    ar = manual.get("access_rules") or {}
    groups = (manual.get("catalog") or {}).get("groups") or []
    metrics = manual.get("metrics") or {}
    check_note = "形式校验通过" if st["valid"] else f"形式校验未通过（{st['error_count']} 处）"
    state = "已验证" if st["status"] == "verified" else "草稿"
    L = [f"# 资产说明书：{a['name']}", ""]
    L.append(f"> 状态：**{state}**｜第 {round_no} 轮｜生成时间 {full['generated_at'][:16]}｜{check_note}")
    L += ["", f"目标表：`{a['target_full']}`" + (f"（{a['table_comment']}）" if a["table_comment"] else ""),
          f"基于知识草稿（分析时间 {full['draft_analysis_time'] or '未记录'}）；行数 {_n(full['rows'])}", ""]
    L += ["## 一句话", row.get("one_sentence", ""), ""]
    L += ["## 一行是什么",
          f"- 类型：**{ROW_KIND_LABELS.get(row.get('kind'), row.get('kind'))}**｜关于：{row.get('subject') or '未写'}",
          f"- 粒度键：{_names(by, row.get('grain_fields'))}｜时间口径：{row.get('time_basis') or '未写'}｜"
          f"更新频率：{row.get('update_frequency') or '未写'}",
          f"- 确认程度：{_c(row.get('confirmation'))}｜依据：{_ev(row.get('evidence'))}", ""]
    L.append("## 取数规则")
    if ar.get("must_filters"):
        L += ["| 必带条件 | 为什么必带 | 涉及的列 |", "|---|---|---|"]
        for fl in ar["must_filters"]:
            L.append(f"| `{_cell(fl.get('condition'))}` | {_cell(fl.get('why'))} | {_cell(_names(by, fl.get('fields')))} |")
    else:
        L.append("- 无必带条件")
    part = ar.get("partition") or {}
    if part.get("column"):
        L.append(f"- 分区：按 `{by[part['column']]['name'] if part['column'] in by else part['column']}` 取数"
                 + (f"；取最新：{_cell(part.get('how_to_pick_latest'))}" if part.get("how_to_pick_latest") else "")
                 + (f"；数据范围：{_cell(part.get('data_range'))}" if part.get("data_range") else ""))
    if ar.get("freshness"):
        L.append(f"- 数据新鲜度：{_cell(ar.get('freshness'))}")
    if ar.get("counting_notes"):
        L.append(f"- 计数与加总：{_cell(ar.get('counting_notes'))}")
    if ar.get("evidence"):
        L.append(f"- 依据：{_ev(ar.get('evidence'))}")
    L.append("")
    L += ["## 列目录", "### 按族",
          "| 族 | 业务名 | 同义说法 | 含义 | 角色 | 列数 | 变化轴 | 单位 | 空值含义 | 确认程度 |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    order = {r: n for n, r in enumerate(ROLES)}
    for g in sorted(groups, key=lambda x: order.get(x.get("role"), 99)):
        L.append(f"| {g.get('id')} | {_cell(g.get('name'))} | {_cell('、'.join(g.get('aliases') or []))} | "
                 f"{_cell(g.get('meaning'))} | {ROLE_LABELS.get(g.get('role'), g.get('role'))} | "
                 f"{len(g.get('fields') or [])} | {_cell(g.get('axis') or '—')} | {_cell(g.get('unit') or '—')} | "
                 f"{_cell(g.get('nullable_meaning') or '—')} | {_c(g.get('confirmation'))} |")
    L += ["", "### 逐列明细", "| 编号 | 列名 | 中文名 | 类型 | 族 | 全链路 | 物理来源 | 可空 | 数据（画像/取值） |",
          "|---|---|---|---|---|---|---|---|---|"]
    for col in full["catalog"]["columns"]:
        origin = ", ".join(f"{p['table'].split('.')[-1]}.{p['field']}" for p in col["origin"]) or "常量/变量"
        data = ", ".join(f"{k}={_n(v)}" for k, v in col["data"].items() if k != "top_values")
        if col["data"].get("top_values"):
            data += "；取值 " + "、".join(f"{x.get('value')}×{_n(x.get('count'))}" for x in col["data"]["top_values"][:6])
        L.append(f"| {col['id']} | {col['name']} | {_cell(col['comment'])} | {col['type'] or '—'} | {col['group']} | "
                 f"{LINEAGE_LABELS.get(col['lineage_kind'], col['lineage_kind'])} | {_cell(origin)} | "
                 f"{'可空' if col['nullable'] is True else '非空' if col['nullable'] is False else '未知'} | {_cell(data or '—')} |")
    L += ["", "## 度量口径", "### 度量", "| 度量 | 定义 | 算法模板 | 过滤 | 时间窗 | 可加性 | 单位 | 确认程度 |",
          "|---|---|---|---|---|---|---|---|"]
    if metrics.get("measures"):
        for m in metrics["measures"]:
            ad = m.get("additive") or {}
            additive = f"{ADDITIVE_LABELS.get(ad.get('time'), '跨时间可加性未知')}；{ad.get('dimension') or ''}" + (
                f"（{ad.get('note')}）" if ad.get("note") else "")
            L.append(f"| {_cell(m.get('name'))} | {_cell(m.get('definition'))} | {_cell(m.get('template') or '—')} | "
                     f"{_cell('；'.join(m.get('filters') or []) or '—')} | {_cell(m.get('time_window') or '—')} | "
                     f"{_cell(additive)} | {_cell(m.get('unit') or '—')} | {_c(m.get('confirmation'))} |")
    else:
        L.append("- 无")
    L += ["", "### 枚举"]
    if metrics.get("enums"):
        L += ["| 枚举 | 列 | 取值 | 依据 | 确认程度 |", "|---|---|---|---|---|"]
        src_label = {"logic": "表达式原文", "data": "实际取值", "both": "表达式原文 + 实际取值"}
        for e in metrics["enums"]:
            vals = "、".join(f"{v.get('value')}={v.get('label')}" if v.get("label") and v.get("label") != v.get("value")
                            else str(v.get("value")) for v in e.get("values") or [])
            L.append(f"| {_cell(e.get('name'))} | {_names(by, [e.get('field')])} | {_cell(vals)} | "
                     f"{src_label.get(e.get('source'), '')} | {_c(e.get('confirmation'))} |")
    else:
        L.append("- 无")
    L += ["", "### 分类规则"]
    if metrics.get("rules"):
        for r in metrics["rules"]:
            L.append(f"- **{_cell(r.get('name'))}**（{_names(by, r.get('fields'))}）：{_cell(r.get('text'))}"
                     + (f"｜模板：`{_cell(r.get('template'))}`" if r.get("template") else "")
                     + (f"｜依据：{_ev(r.get('evidence'))}" if r.get("evidence") else ""))
    else:
        L.append("- 无")
    L += ["", "## 依据与数据检查"]
    ms = st["mandatory"]
    L.append(f"- 粒度键唯一性：{ {True: '成立', False: '被数据否证', None: '未检查'}[ms['grain_unique']] }｜"
             f"行数 {_n(full['rows'])}｜已记录 {ms['check_count']} 笔检查")
    for c in full["data_checks"]:
        v = c["verdict"]
        if c["check"] == "unique":
            verdict = {True: "成立", False: "不成立", None: "判不了"}[v.get("unique")] + \
                f"（{_n(v.get('key_cnt'))} 个不同键 / {_n(v.get('row_cnt'))} 行）"
        elif "holds" in v:
            nums = " / ".join(f"{k}={_n(x)}" for k, x in v.items() if k not in ("holds", "null_rate"))
            verdict = {True: "成立", False: "不成立", None: "判不了"}[v.get("holds")] + (
                f"（{nums}）" if nums else "")
        elif c["check"] == "values":
            verdict = "取值 " + "、".join(str(x) for x in v.get("values") or [])
        elif c["check"] == "profile":
            verdict = f"画像 {_n(v.get('columns_profiled'))} 个列指标"
        elif c["check"] == "row_count":
            verdict = f"{_n(v.get('row_cnt'))} 行"
        else:
            verdict = "只留证，不下结论"
        L.append(f"- {c['id']} {CHECK_LABELS.get(c['check'], c['check'])}"
                 + (f"（{', '.join(c['fields'])}）" if c["fields"] else "")
                 + f"：{c['purpose'] or '—'} → {verdict}")
    flags = field_flags(dossier)
    dead = [by[i]["name"] for i, k in flags.items() if k == "all_null" and i in by]
    if dead:
        L.append(f"- 基础画像里恒空的列：{', '.join(dead)}")
    if not full["data_checks"]:
        L.append("- 尚未记录任何数据检查：以上内容全部只有静态证据")
    L += ["", "## 矛盾提示"]
    if manual.get("conflicts"):
        for c in manual["conflicts"]:
            L.append(f"- [{CONFLICT_LABELS.get(c.get('kind'), c.get('kind'))}] {_cell(c.get('text'))}"
                     + (f"（{_names(by, c.get('fields'))}）" if c.get("fields") else "")
                     + f"｜依据：{_ev(c.get('evidence'))}")
    else:
        L.append("- 无")
    if manual.get("background"):
        L += ["", "## 背景资料"]
        for b in manual["background"]:
            L.append(f"- {_cell(b.get('source'))}（{'已读' if b.get('readable', True) else '读不了，未采用'}）"
                     + (f"：用在了 {'、'.join(b.get('used_for') or [])}" if b.get("used_for") else ""))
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
