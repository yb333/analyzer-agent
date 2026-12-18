#!/usr/bin/env python3
"""semantic_verify —— 数据验证（资产说明书·语义视角 的数据证据层）。

分工：静态证据只说「意图」，数据才说「事实」。本模块负责
    1. 从证据包生成**可执行的剖析脚本**（SQL 由我方写好：模板生成，按方言渲染）
    2. 生成结果模板（模型执行脚本后如实转录，不做任何加工）
    3. 回填结果并判读（确定性规则）：粒度/身份是否成立、哪些列恒空或常量、
       分类与标志的实际取值、引用完整性、被引用键是否唯一
    4. 计算必验项是否齐备（粒度 + 每个身份候选 + 全字段剖析）

引擎不连库：脚本交给模型经库访问能力执行，结果文件回到这里。
只生成只读聚合；大表用 scope（WHERE 谓词文本，基于目标表列）限定范围。

对外：
    build_profile_script(pack, dialect, scope)   → 通用剖析脚本
    build_targeted_script(pack, dialect, scope)  → 专项验证脚本（引用完整性/基数）
    render_script_sql(script) / render_results_template(script)
    merge_results(pack, results)                 → 回填 + 判读（改写 pack["data_evidence"]）
    render_verification_report(pack)             → 人读的验证报告 markdown
    mandatory_status(pack)                       → 必验项齐备情况

Author: 院博
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

PROFILE_CHUNK = 20   # 列画像每条语句聚合多少列（132 列 → 7 条）
TOP_K = 10           # 分类/标志列取值 Top-N
_TMP_PATTERN = re.compile(r"(?:^|\.)(?:tmp|temp)\w*|_tmp\d*$|_temp\d*$", re.IGNORECASE)
_FORBIDDEN = re.compile(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|MERGE|GRANT|REVOKE)\b")

RESULTS_SCHEMA_VERSION = "0.1"


# ═══════════════════════════════════════════════════════════════
# 脚本生成
# ═══════════════════════════════════════════════════════════════

def _limit(dialect: str, n: int) -> str:
    """取前 N 行：Oracle 12c+ 用 FETCH FIRST，其余（GaussDB/DWS、PostgreSQL、sqlite）用 LIMIT。"""
    return f"FETCH FIRST {n} ROWS ONLY" if dialect == "oracle" else f"LIMIT {n}"


def _is_tmp(table: str) -> bool:
    return bool(_TMP_PATTERN.search(table or ""))


def categorical_candidates(pack: dict) -> list:
    """要查实际取值的列：有 CASE 取值对、CHAR(1)、或列名像分类/标志。"""
    return [f for f in pack["fields"]
            if f.get("case_pairs") or f.get("type_kind") == "char1"
            or f.get("role_hint") in ("category", "flag")]


def build_profile_script(pack: dict, dialect: str = "", scope: str = "") -> dict:
    """通用剖析：行数 + 全字段画像（非空数/去重数/最小最大）+ 粒度检查 + 分类取值。

    语句编号：S=行数与列画像，K=粒度（每个身份候选一条），T=分类取值。
    """
    a = pack["asset"]
    target = a["target_full"]
    dialect = dialect or pack.get("provenance", {}).get("dialect") or "dws"
    where = f"\nWHERE {scope}" if scope else ""
    stmts = [{"id": "S001", "kind": "rows", "purpose": "范围内的总行数",
              "sql": f"SELECT COUNT(*) AS row_cnt\nFROM {target}{where}"}]
    for i in range(0, len(pack["fields"]), PROFILE_CHUNK):
        chunk = pack["fields"][i:i + PROFILE_CHUNK]
        parts = []
        for f in chunk:
            col = f["name"]
            parts.append(f"COUNT({col}) AS {f['id']}_notnull")
            parts.append(f"COUNT(DISTINCT {col}) AS {f['id']}_distinct")
            if f.get("type_kind") in ("number", "date", "datetime", "string", "char1", "boolean"):
                parts.append(f"MIN({col}) AS {f['id']}_min")
                parts.append(f"MAX({col}) AS {f['id']}_max")
        stmts.append({
            "id": f"S{len(stmts) + 1:03d}", "kind": "columns",
            "purpose": f"列画像：{chunk[0]['name']} … {chunk[-1]['name']}",
            "field_ids": [f["id"] for f in chunk],
            "sql": "SELECT\n  " + ",\n  ".join(parts) + f"\nFROM {target}{where}",
        })
    for n, c in enumerate(pack["skeleton"]["identity_candidates"], 1):
        cols = ", ".join(c["names"])
        stmts.append({
            "id": f"K{n:03d}", "kind": "grain", "candidate": n - 1,
            "purpose": f"粒度检查：({cols}) 是否唯一（key_cnt 应等于 row_cnt）",
            "sql": f"SELECT COUNT(*) AS key_cnt\nFROM (SELECT DISTINCT {cols}\n"
                   f"FROM {target}{where}) k",
        })
    for n, f in enumerate(categorical_candidates(pack), 1):
        col = f["name"]
        stmts.append({
            "id": f"T{n:03d}", "kind": "top_values", "field_id": f["id"],
            "purpose": f"分类取值：{col}（{f['comment'] or '无中文名'}）出现最多的 {TOP_K} 个值",
            "sql": f"SELECT {col} AS v, COUNT(*) AS n\nFROM {target}{where}\n"
                   f"GROUP BY {col}\nORDER BY n DESC\n{_limit(dialect, TOP_K)}",
        })
    return _script(pack, "profile", stmts, dialect, scope)


def build_targeted_script(pack: dict, dialect: str = "", scope: str = "") -> dict:
    """专项验证：每条被资产携带的关联，查引用完整性与被引用键的唯一性（基数）。

    只处理被引用方是物理表（非临时表）的关联；临时表那条记入 skipped 并注明原因。
    语句编号：Rnnn=引用完整性，Rnnnb=被引用键是否唯一。
    """
    a = pack["asset"]
    target = a["target_full"]
    dialect = dialect or pack.get("provenance", {}).get("dialect") or "dws"
    by_id = {f["id"]: f for f in pack["fields"]}
    stmts, skipped, seen = [], [], set()
    n = 0
    for r in pack.get("relations") or []:
        if not r.get("carried_field_ids"):
            continue
        ref = r["right"] if not _is_tmp(r["right"]["table"]) else r["left"]
        col = by_id[r["carried_field_ids"][0]]["name"]
        key = (col, ref["table"], ref["field"])
        if key in seen:
            continue
        if _is_tmp(ref["table"]) or "." not in ref["table"]:
            skipped.append({"condition": r["condition"],
                            "reason": f"被引用方 {ref['table'] or '（子查询）'} 是临时表，需上游资产的数据"})
            continue
        seen.add(key)
        n += 1
        scoped = f"SELECT {col} FROM {target}" + (f" WHERE {scope}" if scope else "")
        stmts.append({
            "id": f"R{n:03d}", "kind": "ref_integrity", "relation": r["condition"],
            "field_id": r["carried_field_ids"][0], "ref": f"{ref['table']}.{ref['field']}",
            "purpose": f"引用完整性：{col} 在 {ref['table']} 里找不到的行数（orphan_cnt）",
            "sql": f"SELECT COUNT(*) AS orphan_cnt\nFROM ({scoped}) t\n"
                   f"LEFT JOIN {ref['table']} r ON t.{col} = r.{ref['field']}\n"
                   f"WHERE r.{ref['field']} IS NULL",
        })
        stmts.append({
            "id": f"R{n:03d}b", "kind": "ref_key", "relation": r["condition"],
            "field_id": r["carried_field_ids"][0], "ref": f"{ref['table']}.{ref['field']}",
            "purpose": f"基数：{ref['table']}.{ref['field']} 是否唯一（ref_key_distinct 应等于 ref_rows）",
            "sql": f"SELECT COUNT(*) AS ref_rows, COUNT(DISTINCT {ref['field']}) AS ref_key_distinct\n"
                   f"FROM {ref['table']} r",
        })
    return _script(pack, "targeted", stmts, dialect, scope, skipped=skipped)


def _script(pack: dict, kind: str, stmts: list, dialect: str, scope: str, skipped: list = None) -> dict:
    return {
        "schema_version": RESULTS_SCHEMA_VERSION, "kind": kind,
        "script_id": f"{kind}_{pack['asset']['target_table']}",
        "dialect": dialect, "target": pack["asset"]["target_full"], "scope": scope,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "statements": stmts, "skipped": skipped or [],
    }


def ensure_readonly(script: dict) -> None:
    """防线：每条语句必须是单条 SELECT。生成逻辑出错时在这里拦住，不让非只读 SQL 出门。"""
    for s in script["statements"]:
        body = re.sub(r'^\s*(--[^\n]*\n\s*)*', '', s["sql"])
        if ";" in body:
            raise ValueError(f"语句 {s['id']} 含分号（必须是单条语句），拒绝输出")
        if not body.strip().upper().startswith("SELECT") or _FORBIDDEN.search(body.upper()):
            raise ValueError(f"语句 {s['id']} 不是只读查询，拒绝输出")


def render_script_sql(script: dict) -> str:
    ensure_readonly(script)
    lines = [f"-- {script['kind']} 脚本：{script['target']}",
             f"-- 方言：{script['dialect']}｜范围：{script['scope'] or '全表'}｜"
             f"生成时间：{script['generated_at']}",
             "-- 逐条执行（每条都是单条 SELECT，只读聚合）；结果按语句编号转录到结果文件",
             "-- 转录要求：columns 填结果列名，rows 填原始行（每行一个列表），不要加工、不要推算",
             ""]
    for s in script["statements"]:
        lines.append(f"-- [{s['id']}] {s['purpose']}")
        lines.append(s["sql"].rstrip() + ";")
        lines.append("")
    for sk in script.get("skipped") or []:
        lines.append(f"-- [跳过] {sk['reason']}（{sk['condition']}）")
    return "\n".join(lines).rstrip() + "\n"


def render_results_template(script: dict) -> dict:
    """结果模板：模型执行后把每条语句的列名与原始行填进去（status: ok / error / pending）。

    专项脚本的语句自带 field_id / ref / relation（回填时据此归到对应的关联上）。
    """
    statements = {}
    for s in script["statements"]:
        entry = {"purpose": s["purpose"], "status": "pending", "error": "", "columns": [], "rows": []}
        entry.update({k: s[k] for k in ("field_id", "ref", "relation") if s.get(k)})
        statements[s["id"]] = entry
    return {
        "schema_version": RESULTS_SCHEMA_VERSION,
        "script_id": script["script_id"], "kind": script["kind"],
        "dialect": script["dialect"], "target": script["target"], "scope": script["scope"],
        "executed_at": "",
        "statements": statements,
    }


def load_results(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save_json(obj, path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


# ═══════════════════════════════════════════════════════════════
# 回填与判读
# ═══════════════════════════════════════════════════════════════

def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _first_row(res: dict) -> dict:
    cols, rows = res.get("columns") or [], res.get("rows") or []
    return dict(zip(cols, rows[0])) if cols and rows else {}


def merge_results(pack: dict, results: dict) -> dict:
    """结果 → 数据证据（就地改写 pack["data_evidence"]）。返回数据证据 dict。

    profile 与 targeted 两份结果可先后回填，互不覆盖。
    """
    de = pack.get("data_evidence") or {
        "script_ids": [], "executed_at": "", "scope": "",
        "rows": None, "fields": {}, "grain": [], "relations": [], "errors": [],
    }
    de["script_ids"] = sorted(set(de.get("script_ids") or []) | {str(results.get("script_id") or "")})
    de["executed_at"] = results.get("executed_at") or de.get("executed_at") or ""
    de["scope"] = results.get("scope") or de.get("scope") or ""
    field_ids = {f["id"] for f in pack["fields"]}
    cands = pack["skeleton"]["identity_candidates"]
    cat_ids = [f["id"] for f in categorical_candidates(pack)]
    rels = {r["id"]: r for r in de.get("relations") or []}
    errs = [e for e in de.get("errors") or []
            if str(e.get("script_id") or "") != results.get("script_id")]

    for sid, res in (results.get("statements") or {}).items():
        status = str(res.get("status") or "")
        if status == "error":
            errs.append({"script_id": results.get("script_id"), "statement": sid,
                         "error": str(res.get("error") or "")[:300]})
            continue
        if status != "ok":
            continue
        row = _first_row(res)
        if not row and not str(sid).startswith("T"):
            continue
        if sid.startswith("S"):
            if "row_cnt" in row:
                de["rows"] = _num(row["row_cnt"])
            for key, val in row.items():
                fid, _, metric = key.partition("_")
                if fid in field_ids:
                    de["fields"].setdefault(fid, {})[metric] = val
        elif sid.startswith("K"):
            n = int(sid[1:])
            cand = cands[n - 1] if n <= len(cands) else {"names": []}
            key_cnt, rows = _num(row.get("key_cnt")), de.get("rows")
            de["grain"] = [g for g in de.get("grain") or [] if g.get("candidate") != n - 1]
            de["grain"].append({
                "candidate": n - 1, "names": cand["names"], "key_cnt": key_cnt,
                "unique": (key_cnt == rows) if (key_cnt is not None and rows is not None) else None,
            })
        elif sid.startswith("T"):
            n = int(sid[1:])
            if n <= len(cat_ids):
                de["fields"].setdefault(cat_ids[n - 1], {})["top_values"] = [
                    {"value": r[0], "count": r[1] if len(r) > 1 else None}
                    for r in (res.get("rows") or []) if r]
        elif sid.startswith("R"):
            rid = sid.rstrip("b")
            rel = rels.setdefault(rid, {"id": rid})
            for k in ("field_id", "ref", "relation"):
                if res.get(k):
                    rel[k] = res[k]
            if sid.endswith("b"):
                ref_rows, ref_dist = _num(row.get("ref_rows")), _num(row.get("ref_key_distinct"))
                rel.update({"ref_rows": ref_rows, "ref_key_distinct": ref_dist,
                            "ref_key_unique": (ref_rows == ref_dist)
                            if (ref_rows is not None and ref_dist is not None) else None})
            else:
                rel["orphan_cnt"] = _num(row.get("orphan_cnt"))

    de["relations"] = list(rels.values())
    de["errors"] = errs
    rows = de.get("rows")
    if rows:
        for fid, fe in de["fields"].items():
            nn = _num(fe.get("notnull"))
            if nn is not None:
                fe["null_rate"] = round(max(0.0, 1 - nn / rows), 4)
    pack["data_evidence"] = de
    return de


def mandatory_status(pack: dict) -> dict:
    """必验项：全字段剖析（行数 + 每列的去重数）、粒度（每个身份候选都有结论）。

    没有身份候选时，粒度一项只要求拿到行数（没有键可查，由卡上的待裁决说明）。
    """
    de = pack.get("data_evidence") or {}
    fe = de.get("fields") or {}
    profile_done = de.get("rows") is not None and all(
        f["id"] in fe and "distinct" in fe[f["id"]] for f in pack["fields"])
    grain_by = {g.get("candidate"): g for g in de.get("grain") or []}
    items = []
    for i, c in enumerate(pack["skeleton"]["identity_candidates"]):
        g = grain_by.get(i)
        items.append({"names": c["names"], "done": bool(g) and g.get("unique") is not None,
                      "unique": g.get("unique") if g else None})
    grain_done = all(x["done"] for x in items) if items else de.get("rows") is not None
    return {"profile": profile_done, "grain": grain_done, "grain_items": items,
            "verified": profile_done and grain_done}


def field_flags(pack: dict) -> dict:
    """按数据给每列打形态标记（恒空/常量/二值/单列唯一）。没回填或行数为 0 时不打。"""
    de = pack.get("data_evidence") or {}
    rows = de.get("rows")
    out = {}
    if not rows:
        return out
    for f in pack["fields"]:
        fe = de.get("fields", {}).get(f["id"]) or {}
        nn, dist = _num(fe.get("notnull")), _num(fe.get("distinct"))
        if nn is None or dist is None:
            continue
        if nn == 0:
            out[f["id"]] = "all_null"
        elif dist <= 1:
            out[f["id"]] = "constant"
        elif dist == rows:
            out[f["id"]] = "unique"
        elif dist == 2:
            out[f["id"]] = "binary"
    return out


# ═══════════════════════════════════════════════════════════════
# 验证报告
# ═══════════════════════════════════════════════════════════════

def _fmt(v) -> str:
    if v is None:
        return "未取到"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


_LABEL = {"all_null": "恒空列（属性不成立）", "constant": "常量列（取值只有一个）",
          "binary": "二值列（像标志）", "unique": "单列唯一（像身份）"}


def render_verification_report(pack: dict) -> str:
    """验证报告 markdown：粒度、属性形态、分类取值、引用、失败项、必验状态。"""
    de = pack.get("data_evidence") or {}
    ms = mandatory_status(pack)
    lines = ["# 数据验证报告", "",
             f"- 范围：{de.get('scope') or '全表'}｜执行时间：{de.get('executed_at') or '未填'}"
             f"｜行数：{_fmt(de.get('rows'))}",
             f"- 必验项：全字段剖析 {'齐' if ms['profile'] else '缺'}｜粒度 "
             f"{'齐' if ms['grain'] else '缺'} → **{'已验证' if ms['verified'] else '未验证'}**",
             "", "## 粒度"]
    if ms["grain_items"]:
        grain_by = {g.get("candidate"): g for g in de.get("grain") or []}
        for i, c in enumerate(pack["skeleton"]["identity_candidates"]):
            g = grain_by.get(i)
            key_cnt = _fmt(g.get("key_cnt")) if g else "未取到"
            verdict = {"成立": "成立（唯一）", "重复": "不成立（有重复）"}.get(
                ms["grain_items"][i].get("verdict", ""), "")
            if not verdict:
                uniq = g.get("unique") if g else None
                verdict = {True: "成立（唯一）", False: "不成立（有重复）", None: "未取到"}[uniq]
            bases = "、".join(c["bases"])
            lines.append(f"- ({', '.join(c['names'])})［依据 {bases}］：去重后 {key_cnt} 行 / "
                         f"总 {_fmt(de.get('rows'))} 行 → {verdict}")
    else:
        lines.append("- 没有身份候选（静态上找不到键）；只取了行数" if de.get("rows") is not None
                     else "- 尚无粒度检查结果")
    lines += ["", "## 属性形态（按数据）"]
    flags = field_flags(pack)
    for key, label in _LABEL.items():
        group = [f for f in pack["fields"] if flags.get(f["id"]) == key]
        if not group:
            continue
        if key == "unique":
            # 度量列取值天然几乎不重复，「单列唯一」只对非度量列有身份含义
            named = [f["name"] for f in group if f.get("role_hint") != "measure"
                     and f.get("transform_type") not in ("aggregate", "pivot")]
            lines.append(f"- {label}：{', '.join(named) or '无'}"
                         + (f"（另有 {len(group) - len(named)} 个度量列取值不重复，不列）"
                            if len(group) > len(named) else ""))
        else:
            lines.append(f"- {label}：{', '.join(f['name'] for f in group)}")
    high_null = [f"{f['name']}（{de.get('fields', {}).get(f['id'], {}).get('null_rate', 0):.0%}）"
                 for f in pack["fields"]
                 if (de.get("fields", {}).get(f["id"], {}).get("null_rate") or 0) >= 0.5
                 and flags.get(f["id"]) != "all_null"]
    if high_null:
        lines.append(f"- 空值过半的列：{', '.join(high_null)}")
    if not flags:
        lines.append("- 尚无列画像结果")
    lines += ["", "## 分类取值（实际）"]
    shown = False
    for f in pack["fields"]:
        vals = (de.get("fields", {}).get(f["id"]) or {}).get("top_values")
        if not vals:
            continue
        shown = True
        actual = [str(v.get("value")) for v in vals]
        pairs = f.get("case_pairs") or {}
        # 逻辑声明的取值域 = CASE 的结果字面量（THEN/ELSE）；判断列的取值属于另一列，只作说明
        declared = sorted({p["label"] for p in pairs.get("pairs", [])}
                          | ({pairs["default"]} if pairs.get("default") else set()))
        note = ""
        if declared:
            extra = [v for v in actual if v not in declared]
            missing = [v for v in declared if v not in actual]
            note = (f"；逻辑里结果取值 {declared}（判断列 {pairs.get('field') or '未知'}），"
                    f"实际多出 {extra or '无'}、未见 {missing or '无'}")
        shown_vals = ", ".join(f"{v.get('value')}×{v.get('count')}" for v in vals)
        lines.append(f"- {f['name']}：{shown_vals}{note}")
    if not shown:
        lines.append("- 尚无分类取值结果")
    lines += ["", "## 引用完整性"]
    shown = False
    for rel in de.get("relations") or []:
        shown = True
        lines.append(f"- {rel.get('id')}：孤儿行 {_fmt(rel.get('orphan_cnt'))}｜"
                     f"被引用键唯一：{rel.get('ref_key_unique')}"
                     f"（去重 {_fmt(rel.get('ref_key_distinct'))} / {_fmt(rel.get('ref_rows'))} 行）")
    if not shown:
        lines.append("- 尚无引用检查结果（专项验证脚本尚未执行）")
    if de.get("errors"):
        lines += ["", "## 执行失败的语句"]
        lines += [f"- {e.get('script_id')} / {e.get('statement')}：{e.get('error')}" for e in de["errors"]]
    lines.append("")
    return "\n".join(lines)
