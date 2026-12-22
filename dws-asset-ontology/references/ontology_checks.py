#!/usr/bin/env python3
"""ontology_checks —— 查数据：检查记录与判主张（本体技能里「查」的这一侧）。

分工原则（用户定调 2026-12-18）：确定性的动作、能完全准确反映现状的，交给脚本；
判断归模型。所以这一层只有两样东西是工具做的：

1. **可选的基础画像 SQL**：行数 + 每列的非空数/去重数/最小最大。这是对现状的如实统计，
   不含任何判断。工具起草，模型决定跑不跑。
2. **检查记录与判主张**：模型在整理过程中哪里起了疑问，就自己写一条 SQL、经库访问
   能力执行，然后把这次检查记下来（目的、SQL、原始结果、要证明什么）。工具不关心 SQL
   怎么写，只按检查类型认结果列的别名，从原始数字判断这条主张成不成立，并留档。

约定的检查类型与结果列别名（工具只认别名）：
    row_count      row_cnt                              范围内总行数
    profile        F001_notnull/F001_distinct/…         基础画像（列名即字段编号）
    unique         key_cnt [row_cnt]                    这组列的去重键数；与行数比
    not_null       null_cnt [row_cnt]                   这列的空值数
    values         v, n                                这列的实际取值与次数（多行）
    ref_integrity  orphan_cnt                          这列在被引用表里找不到的行数
    recompute      diff_cnt                            按定义重算与存量值不一致的行数
    other          （不判）                              只留证的任意查询

本技能不连库：SQL 由模型经库访问能力执行。这里不生成任何带判断的查询；
本模块只依赖标准库，只读 /analyze 留下的知识草稿（从不改写它）。

对外：
    build_profile_script(pack, dialect, scope)   可选基础画像脚本
    render_script_sql(script) / ensure_readonly(script)
    parse_result_text(text)                     结果文本（CSV/TSV/Markdown 表）→ [{columns, rows}]
    make_check(pack, check, fields, purpose, sql, tables, scope) → 记录条目
    judge_checks(dossier, entries)              逐条判主张 → dossier["data_evidence"]（内存里；落盘由
                                               ontology_view.save_data_evidence 写到 side-car）
    unique_verdict / holds / actual_values      校验层问「某主张有没有数据支撑」
    mandatory_status(pack, grain_ids)           必验门：行数 + 所声明粒度键的唯一性检查成立
    render_verification_report(pack, grain_ids)

Author: 院博
"""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import datetime
from pathlib import Path

PROFILE_CHUNK = 20   # 列画像每条语句聚合多少列（132 列 → 7 条）

CHECKS = ("row_count", "profile", "unique", "not_null", "values", "ref_integrity", "recompute", "other")
CHECK_LABELS = {"row_count": "行数", "profile": "基础画像", "unique": "唯一性", "not_null": "非空",
                "values": "实际取值", "ref_integrity": "引用完整性", "recompute": "重算比对",
                "other": "留证"}
CHECK_REQUIRED_COLUMNS = {
    "row_count": ["row_cnt"], "unique": ["key_cnt"], "not_null": ["null_cnt"],
    "values": ["v", "n"], "ref_integrity": ["orphan_cnt"], "recompute": ["diff_cnt"],
}
# 各检查类型要带几个字段：1 = 恰好一列；-1 = 至少一列；0 = 不限
CHECK_FIELD_COUNT = {"row_count": 0, "profile": 0, "unique": -1, "not_null": 1, "values": 1,
                     "ref_integrity": 1, "recompute": 1, "other": 0}
CHECK_CONTRACT = """# 数据检查的记录约定

模型自己写 SQL、自己执行，然后每次检查记一笔。工具不看 SQL 怎么写，只按检查类型认结果列的**别名**，
从原始数字判断主张成不成立。

| 检查类型 | 带几个字段 | 结果列别名 | 工具怎么判 |
|---|---|---|---|
| row_count | 不带 | row_cnt | 记下行数 |
| profile | 不带 | F001_notnull / F001_distinct / F001_min / F001_max … | 逐列记事实（基础画像脚本原样跑完直接记） |
| unique | 1~N 个 | key_cnt（可同带 row_cnt） | key_cnt 等于行数 → 成立；否则不成立 |
| not_null | 1 个 | null_cnt（可同带 row_cnt） | null_cnt 为 0 → 成立 |
| values | 1 个 | v、n（多行） | 记下实际取值与次数 |
| ref_integrity | 1 个 | orphan_cnt | orphan_cnt 为 0 → 成立 |
| recompute | 1 个 | diff_cnt | diff_cnt 为 0 → 成立 |
| other | 可不带 | 不判 | 只留证（任意查询） |

结果文本：表头一行 + 数据行，CSV、制表符分隔或 Markdown 表格都认；一个文件里可以放多张表，
用空行隔开（基础画像的多条语句结果可以放在一个文件里一次记）。

例（记一次唯一性检查；命令写成一行，SQL 里有引号不好转义时用 --sql-file）：
    python run.py --asset-dir {资产目录} --stage log --check unique --fields F001,F128 --purpose "客户+日期是否唯一" --sql "SELECT COUNT(*) AS key_cnt FROM (SELECT DISTINCT cust_id, data_date FROM dws.dwb_cust_asset_d) t" --result-file result.txt
"""

_FIELD_METRIC_RE = re.compile(r"^(F\d{3})_(notnull|distinct|min|max)$", re.IGNORECASE)


class CheckError(ValueError):
    """检查记录不合约（类型、字段、结果列缺别名）。调用方打印后 exit 2。"""


# ═══════════════════════════════════════════════════════════════
# 可选基础画像脚本（只含事实）
# ═══════════════════════════════════════════════════════════════

def build_profile_script(pack: dict, dialect: str = "", scope: str = "") -> dict:
    """基础画像：行数 + 全列的非空数/去重数/最小最大。不含粒度、取值等任何带判断的查询。"""
    a = pack["asset"]
    target = a["target_full"]
    dialect = dialect or pack.get("provenance", {}).get("dialect") or "dws"
    where = f"\nWHERE {scope}" if scope else ""
    stmts = [{"id": "S001", "kind": "rows", "check": "row_count",
              "purpose": "范围内的总行数（记为 row_count）",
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
            "id": f"S{len(stmts) + 1:03d}", "kind": "columns", "check": "profile",
            "purpose": f"列画像：{chunk[0]['name']} … {chunk[-1]['name']}（记为 profile）",
            "field_ids": [f["id"] for f in chunk],
            "sql": "SELECT\n  " + ",\n  ".join(parts) + f"\nFROM {target}{where}",
        })
    return {
        "schema_version": "0.2", "kind": "profile",
        "script_id": f"profile_{a['target_table']}",
        "dialect": dialect, "target": target, "scope": scope,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "statements": stmts,
    }


_FORBIDDEN = re.compile(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|MERGE|GRANT|REVOKE)\b")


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
             "-- 可选的基础画像：只有行数与各列的非空数/去重数/最小最大，不含任何判断",
             "-- 跑不跑由你决定；跑完把每条语句的结果记成一笔检查（S001 记 row_count，其余记 profile）",
             ""]
    for s in script["statements"]:
        lines.append(f"-- [{s['id']}] {s['purpose']}")
        lines.append(s["sql"].rstrip() + ";")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


# ═══════════════════════════════════════════════════════════════
# 结果文本解析
# ═══════════════════════════════════════════════════════════════

def _split_row(line: str) -> list:
    if "\t" in line:
        return [c.strip() for c in line.split("\t")]
    s = line.strip()
    if s.startswith("|") and s.endswith("|") and s.count("|") >= 2:
        return [c.strip() for c in s.strip("|").split("|")]
    return [c.strip() for c in next(csv.reader(io.StringIO(line)))]


def parse_result_text(text: str) -> list:
    """结果文本 → [{columns, rows}]。表头一行 + 数据行；CSV / 制表符 / Markdown 表格；空行分表。"""
    tables, block = [], []
    for raw in str(text or "").splitlines():
        if not raw.strip():
            if block:
                tables.append(block)
                block = []
            continue
        # Markdown 表格的分隔行（|---|---:|）跳过
        if re.fullmatch(r"\s*\|?[\s:\-|]+\|?\s*", raw) and "-" in raw:
            continue
        block.append(raw)
    if block:
        tables.append(block)
    out = []
    for lines in tables:
        rows = [_split_row(l) for l in lines]
        header, body = rows[0], rows[1:]
        cols = [c.strip() for c in header]
        out.append({"columns": cols, "rows": body})
    return out


def parse_result_file(path) -> list:
    return parse_result_text(Path(path).read_text(encoding="utf-8", errors="replace"))


# ═══════════════════════════════════════════════════════════════
# 检查记录
# ═══════════════════════════════════════════════════════════════

def _resolve_fields(pack: dict, fields) -> list:
    """字段参数（编号或列名）→ 字段编号列表。认不出抛 CheckError。"""
    by_id = {f["id"]: f for f in pack["fields"]}
    by_name = {f["name"]: f["id"] for f in pack["fields"]}
    out = []
    for x in fields or []:
        key = str(x or "").strip()
        fid = key.upper() if key.upper() in by_id else by_name.get(key.lower())
        if not fid:
            raise CheckError(f"字段 {x!r} 在知识草稿里不存在（可填编号 F001 或列名）")
        if fid not in out:
            out.append(fid)
    return out


def make_check(pack: dict, check: str, fields, purpose: str, sql: str, tables: list,
               scope: str = "", logged_at: str = "") -> dict:
    """一次数据检查 → 记录条目（未判）。检查类型、字段数、结果列别名不合约定时抛 CheckError。"""
    check = str(check or "").strip()
    if check not in CHECKS:
        raise CheckError(f"检查类型 {check!r} 不认识，只能是 {CHECKS}")
    fids = _resolve_fields(pack, fields)
    need = CHECK_FIELD_COUNT[check]
    if need == 1 and len(fids) != 1:
        raise CheckError(f"{check} 检查要带且只带 1 个字段（--fields），现在 {len(fids)} 个")
    if need == -1 and not fids:
        raise CheckError(f"{check} 检查至少要带 1 个字段（--fields）")
    if not tables:
        raise CheckError("结果为空：没有解析到任何表（需要表头一行 + 数据行）")
    table = tables[0]
    if check == "profile" and len(tables) > 1:
        table = None      # 基础画像多表合一：逐表并进同一个条目
    cols_lower = {} if table is None else {c.lower(): i for i, c in enumerate(table["columns"])}
    if table is not None:
        missing = [c for c in CHECK_REQUIRED_COLUMNS.get(check, []) if c.lower() not in cols_lower]
        if missing:
            raise CheckError(f"结果里缺列 {missing}——{check} 检查要求 SQL 结果带这些别名"
                             f"（见 --stage checks）")
    if check == "profile":
        # 基础画像多表合一：每表一行、列名不同（F001_notnull …），并成一张宽表（一行）
        merged_cols, merged_vals, seen = [], [], set()
        for t in tables:
            if not t["rows"]:
                continue
            for c, v in zip(t["columns"], t["rows"][0]):
                if c.lower() in seen:
                    continue
                seen.add(c.lower())
                merged_cols.append(c)
                merged_vals.append(v)
        table = {"columns": merged_cols, "rows": [merged_vals] if merged_vals else []}
    return {
        "check": check, "fields": fids, "purpose": str(purpose or "").strip(),
        "scope": scope or "", "sql": str(sql or "").strip(),
        "columns": table["columns"], "rows": table["rows"],
        "logged_at": logged_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }


def read_log(path) -> list:
    p = Path(path)
    if not p.exists():
        return []
    out = []
    for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError as e:
            raise CheckError(f"{p.name} 第 {n} 行不是合法 JSON：{e}") from e
    return out


def append_log(path, entry: dict) -> int:
    """追加一条记录，返回序号（从 1 起）。文件一行一条 JSON。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    n = sum(1 for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()) if p.exists() else 0
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return n + 1


# ═══════════════════════════════════════════════════════════════
# 判主张
# ═══════════════════════════════════════════════════════════════

def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _fact(v, numeric: bool):
    """画像事实值：计数与数值列的最小最大转成数字，文本/日期列的最小最大保留原文。

    结果可能来自库的直接返回（数字）也可能来自模型记下的结果文本（字符串），统一成同一种形态，
    证据才不随到达方式变样。
    """
    if numeric:
        n = _num(v)
        if n is not None:
            return int(n) if n.is_integer() else n
    return v


def judge_checks(pack: dict, entries: list) -> dict:
    """逐条判主张 → pack["data_evidence"]（整体重算，可重复执行）。

    data_evidence = {checks: [条目 + verdict], rows, fields: {Fxxx: 画像事实/实际取值}, errors: []}
    """
    de = {"checks": [], "rows": None, "fields": {}, "errors": []}
    for n, e in enumerate(entries, 1):
        entry = {"id": f"C{n:03d}", **{k: e.get(k) for k in
                                        ("check", "fields", "purpose", "scope", "sql", "columns",
                                         "rows", "logged_at")}}
        verdict, error = {}, ""
        check = entry["check"]
        cols = [str(c).lower() for c in (entry["columns"] or [])]
        rows = entry["rows"] or []
        row = dict(zip(cols, rows[0])) if cols and rows else {}
        try:
            # 手写进 JSONL 的记录绕过了 make_check 的合约校验：这里再认一次别名
            missing = [c for c in CHECK_REQUIRED_COLUMNS.get(check, []) if c not in row]
            if missing:
                raise CheckError(f"结果里缺列 {missing}（{check} 检查要求的结果列别名）")
            if check == "row_count":
                val = _num(row.get("row_cnt"))
                if val is not None:
                    de["rows"] = val
                verdict = {"row_cnt": val}
            elif check == "profile":
                picked = 0
                kinds = {f["id"]: f.get("type_kind") for f in pack.get("fields") or []}
                for key, val in row.items():
                    m = _FIELD_METRIC_RE.match(key)
                    if m:
                        fid, metric = m.group(1).upper(), m.group(2).lower()
                        numeric = metric in ("notnull", "distinct") or kinds.get(fid) == "number"
                        de["fields"].setdefault(fid, {})[metric] = _fact(val, numeric)
                        picked += 1
                verdict = {"columns_profiled": picked}
            elif check == "unique":
                key_cnt = _num(row.get("key_cnt"))
                row_cnt = _num(row.get("row_cnt"))
                if row_cnt is None:
                    row_cnt = de.get("rows")
                verdict = {"key_cnt": key_cnt, "row_cnt": row_cnt,
                           "unique": (key_cnt == row_cnt) if (key_cnt is not None and row_cnt is not None) else None}
            elif check == "not_null":
                null_cnt = _num(row.get("null_cnt"))
                row_cnt = _num(row.get("row_cnt"))
                if row_cnt is None:
                    row_cnt = de.get("rows")
                rate = (null_cnt / row_cnt) if (null_cnt is not None and row_cnt) else None
                verdict = {"null_cnt": null_cnt, "row_cnt": row_cnt,
                           "holds": (null_cnt == 0) if null_cnt is not None else None,
                           "null_rate": rate}
            elif check == "values":
                vi, ni = cols.index("v"), cols.index("n")
                vals = [{"value": r[vi], "count": r[ni] if ni < len(r) else None}
                        for r in rows if len(r) > vi]
                if entry["fields"]:
                    de["fields"].setdefault(entry["fields"][0], {})["top_values"] = vals
                verdict = {"values": [v["value"] for v in vals]}
            elif check == "ref_integrity":
                orphan = _num(row.get("orphan_cnt"))
                verdict = {"orphan_cnt": orphan, "holds": (orphan == 0) if orphan is not None else None}
            elif check == "recompute":
                diff = _num(row.get("diff_cnt"))
                row_cnt = _num(row.get("row_cnt"))
                if row_cnt is None:
                    row_cnt = de.get("rows")
                verdict = {"diff_cnt": diff, "row_cnt": row_cnt,
                           "holds": (diff == 0) if diff is not None else None}
        except CheckError as ex:      # 单条坏记录不拖垮整体
            error = str(ex)
        except Exception as ex:
            error = f"{type(ex).__name__}: {ex}"
        if error:
            de["errors"].append({"id": entry["id"], "error": error})
            verdict = {}
        entry["verdict"] = verdict
        de["checks"].append(entry)
    rows = de.get("rows")
    if rows is not None:
        # 行数可能是后记的：先记的唯一性/非空检查当时没行数可比，现在回头补判
        # （记的先后顺序不该影响结论）
        for c in de["checks"]:
            v = c.get("verdict") or {}
            if v.get("row_cnt") is None and v.get("key_cnt" if c["check"] == "unique" else "null_cnt") is not None \
                    and c["check"] in ("unique", "not_null"):
                v["row_cnt"] = rows
                if c["check"] == "unique":
                    v["unique"] = (v["key_cnt"] == rows)
                elif rows:
                    v["null_rate"] = v["null_cnt"] / rows
    if rows:
        for fid, fe in de["fields"].items():
            nn = _num(fe.get("notnull"))
            if nn is not None:
                fe["null_rate"] = round(max(0.0, 1 - nn / rows), 4)
    pack["data_evidence"] = de
    return de


# ── 校验层问「有没有数据支撑」──

def _matching(pack: dict, check: str, ids) -> list:
    want = set(ids or [])
    return [c for c in ((pack.get("data_evidence") or {}).get("checks") or [])
            if c.get("check") == check and set(c.get("fields") or []) == want]


def unique_verdict(pack: dict, ids):
    """这组列最近一次唯一性检查的结论：True / False / None（没查过或判不了）。"""
    hits = _matching(pack, "unique", ids)
    return hits[-1]["verdict"].get("unique") if hits else None


def holds(pack: dict, check: str, ids) -> bool:
    """这组字段有没有一条成立（holds=True）的此类检查。"""
    return any(c.get("verdict", {}).get("holds") is True for c in _matching(pack, check, ids))


def actual_values(pack: dict, fid: str) -> list:
    return [v.get("value") for v in
            ((pack.get("data_evidence") or {}).get("fields", {}).get(fid) or {}).get("top_values") or []]


def mandatory_status(pack: dict, grain_ids) -> dict:
    """必验门：拿到行数，且卡上声明的粒度键做过唯一性检查并成立，才算已验证。

    粒度键被数据否证（检查做过、结论是不唯一）时不算——模型应回头改粒度键。
    """
    de = pack.get("data_evidence") or {}
    uv = unique_verdict(pack, grain_ids) if grain_ids else None
    has_rows = de.get("rows") is not None
    return {"rows": has_rows, "grain_unique": uv, "grain_done": uv is not None,
            "verified": has_rows and uv is True,
            "check_count": len(de.get("checks") or [])}


def field_flags(pack: dict) -> dict:
    """按基础画像给每列打形态标记（恒空/常量/二值/单列唯一）。没记画像或行数未知时不打。"""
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
# 报告
# ═══════════════════════════════════════════════════════════════

def _fmt(v) -> str:
    if v is None:
        return "未取到"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _names(pack: dict, ids) -> str:
    by = {f["id"]: f["name"] for f in pack["fields"]}
    return ", ".join(by.get(i, i) for i in (ids or [])) or "—"


def _verdict_text(check: str, v: dict) -> str:
    if not v:
        return "不判（留证）"
    if check == "row_count":
        return f"行数 {_fmt(v.get('row_cnt'))}"
    if check == "profile":
        return f"记了 {_fmt(v.get('columns_profiled'))} 个列指标"
    if check == "unique":
        return {True: f"成立（{_fmt(v.get('key_cnt'))} 个不同键 = 行数 {_fmt(v.get('row_cnt'))}）",
                False: f"不成立（{_fmt(v.get('key_cnt'))} 个不同键 ≠ 行数 {_fmt(v.get('row_cnt'))}）",
                None: "判不了（没有行数可比）"}[v.get("unique")]
    if check in ("not_null", "ref_integrity", "recompute"):
        key = {"not_null": "null_cnt", "ref_integrity": "orphan_cnt", "recompute": "diff_cnt"}[check]
        return {True: "成立", False: f"不成立（{key}={_fmt(v.get(key))}）", None: "判不了"}[v.get("holds")]
    if check == "values":
        return "实际取值：" + "、".join(f"{x}" for x in (v.get("values") or []))
    return ""


def render_verification_report(pack: dict, grain_ids=None) -> str:
    """数据检查报告 markdown：必验门、检查记录、基础画像里的事实。"""
    de = pack.get("data_evidence") or {}
    ms = mandatory_status(pack, grain_ids)
    grain_text = {True: "成立", False: "被数据否证", None: "未检查"}[ms["grain_unique"]]
    lines = ["# 数据检查报告", "",
             f"- 已记录检查 {ms['check_count']} 笔｜行数：{_fmt(de.get('rows'))}",
             f"- 必验门：行数 {'有' if ms['rows'] else '缺'}｜所声明粒度键的唯一性 {grain_text}"
             f" → **{'已验证' if ms['verified'] else '未验证'}**",
             "", "## 检查记录"]
    if de.get("checks"):
        lines.append("| 编号 | 检查 | 字段 | 目的 | 结论 |")
        lines.append("|---|---|---|---|---|")
        for c in de["checks"]:
            lines.append(f"| {c['id']} | {CHECK_LABELS.get(c['check'], c['check'])} | "
                         f"{_names(pack, c.get('fields'))} | {c.get('purpose') or '—'} | "
                         f"{_verdict_text(c['check'], c.get('verdict') or {})} |")
    else:
        lines.append("- 还没有记录任何数据检查")
    lines += ["", "## 基础画像里的事实"]
    flags = field_flags(pack)
    if flags:
        for key, label in (("all_null", "恒空列"), ("constant", "常量列"), ("binary", "二值列")):
            names = [f["name"] for f in pack["fields"] if flags.get(f["id"]) == key]
            if names:
                lines.append(f"- {label}：{', '.join(names)}")
        high_null = [f"{f['name']}（{(de.get('fields', {}).get(f['id'], {}) or {}).get('null_rate', 0):.0%}）"
                     for f in pack["fields"]
                     if ((de.get("fields", {}).get(f["id"], {}) or {}).get("null_rate") or 0) >= 0.5
                     and flags.get(f["id"]) != "all_null"]
        if high_null:
            lines.append(f"- 空值过半的列：{', '.join(high_null)}")
    else:
        lines.append("- 没有基础画像记录（可选：跑工具起草的 profile.sql，把结果按 profile / row_count 记账）")
    if de.get("errors"):
        lines += ["", "## 判不了的记录"]
        lines += [f"- {e['id']}：{e['error']}" for e in de["errors"]]
    lines.append("")
    return "\n".join(lines)
