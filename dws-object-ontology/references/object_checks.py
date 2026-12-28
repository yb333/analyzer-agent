#!/usr/bin/env python3
"""object_checks —— 对象级的数据检查：关联列画像、记账、主张求值、报告。

与资产级（dws-asset-ontology/references/ontology_checks.py）是同一套办法：模型写 SQL、写一句主张，工具按结果算真假。
两个技能各自独立安装、互不 import，所以「结果怎么读、主张怎么写、日志怎么记」这一段是从资产级**原样拷贝**的
（标了【与资产级同源】的区间，一个字都没改）；tests/test_object_checks.py 守着两份必须逐字一致——
主张的写法只能有一套，模型在两个技能里学到的习惯才不会打架。

    build_profile_script(facts)      关联列画像：每张表每个关联列的行数、去重数、空值数（数据验证的第一步）
    make_profile / make_check       一条记录（画像 / 模型自己的检查）
    judge(entries)                  重算全部记录 → 证据（检查编号 O001…）
    render_verification_report      检查报告

Author: 院博
"""

from __future__ import annotations

import ast
import csv
import io
import json
import operator
import re
from datetime import datetime
from pathlib import Path


# ═══════════════════════════════════════════════════════════════
# 【与资产级同源】以下区间原样拷贝自 ontology_checks.py，不要在这里单方面修改
# ═══════════════════════════════════════════════════════════════

class CheckError(ValueError):
    """检查记录不合形（缺目的/SQL/结果、字段不存在、主张写法认不出）。调用方打印后 exit 2。"""


_FORBIDDEN = re.compile(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|MERGE|GRANT|REVOKE)\b")


def ensure_readonly(script: dict) -> None:
    """防线：每条语句必须是单条 SELECT。生成逻辑出错时在这里拦住，不让非只读 SQL 出门。"""
    for s in script["statements"]:
        body = re.sub(r'^\s*(--[^\n]*\n\s*)*', '', s["sql"])
        if ";" in body:
            raise ValueError(f"语句 {s['id']} 含分号（必须是单条语句），拒绝输出")
        if not body.strip().upper().startswith("SELECT") or _FORBIDDEN.search(body.upper()):
            raise ValueError(f"语句 {s['id']} 不是只读查询，拒绝输出")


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


_ALLOWED = (ast.Expression, ast.BoolOp, ast.And, ast.Or, ast.UnaryOp, ast.Not, ast.Compare,
            ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.FloorDiv,
            ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn,
            ast.Constant, ast.Name, ast.Load, ast.Tuple, ast.List)


_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.Div: operator.truediv, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv}


_CMPOPS = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le,
           ast.Gt: operator.gt, ast.GtE: operator.ge,
           ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b}


_CLAIM_WORDS = "只能写列名、数字、字符串、比较、and/or/not、加减乘除、括号、in"


_Missing = object()


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _cell(v):
    """结果单元 → 数或字符串；空与 NULL 类写法 → None。"""
    if v is None:
        return None
    s = str(v).strip()
    if s == "" or s.upper() in ("NULL", "\\N", "N/A"):
        return None
    n = _num(s)
    return int(n) if n is not None and n.is_integer() and re.fullmatch(r"-?\d+", s) else (n if n is not None else s)


def _normalize_claim(text: str) -> str:
    """迁就 SQL 的习惯写法：单独的 = 当相等，<> 当不等（引号里的内容不动）。"""
    out, quote = [], ""
    i = 0
    while i < len(text):
        ch = text[i]
        if quote:
            out.append(ch)
            if ch == quote:
                quote = ""
        elif ch in ("'", '"'):
            quote = ch
            out.append(ch)
        elif text.startswith("<>", i):
            out.append("!=")
            i += 1
        elif ch == "=" and not (out and out[-1] in "=!<>" ) and not text.startswith("==", i):
            out.append("==")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def compile_claim(claim: str):
    """主张 → 语法树。写法认不出抛 CheckError；空主张返回 None。"""
    text = _normalize_claim(str(claim or "").strip())
    if not text:
        return None
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as e:
        raise CheckError(f"主张写法认不出：{claim!r}（{e.msg}）") from None
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED):
            raise CheckError(f"主张 {claim!r} {_CLAIM_WORDS}")
    return tree.body


def claim_names(claim: str) -> list:
    node = compile_claim(claim)
    return sorted({n.id for n in ast.walk(node) if isinstance(n, ast.Name)}) if node is not None else []


class _Undecidable(Exception):
    """主张里用到的值取不到（列不在结果里、单元是空值）：这一行判不了。"""


def _eval(node, env):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        v = env.get(node.id.lower(), _Missing)
        if v is _Missing or v is None:
            raise _Undecidable(node.id)
        return v
    if isinstance(node, (ast.Tuple, ast.List)):
        return [_eval(e, env) for e in node.elts]
    if isinstance(node, ast.UnaryOp):
        return not _eval(node.operand, env)
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            return all(_eval(v, env) is True for v in node.values)
        return any(_eval(v, env) is True for v in node.values)
    if isinstance(node, ast.BinOp):
        return _BINOPS[type(node.op)](_eval(node.left, env), _eval(node.right, env))
    left = _eval(node.left, env)
    for op, right_node in zip(node.ops, node.comparators):
        right = _eval(right_node, env)
        ok = _CMPOPS[type(op)](left, right)
        if ok is not True:
            return ok
        left = right
    return True


def evaluate_claim(claim: str, table: dict):
    """主张对着一张表逐行算：全部为真 → True；有一行为假 → False；判不了 → None。

    判不了：没有主张、结果没有数据行、主张里的列不在结果里、数与字符串相比较之类算不动的。
    """
    node = compile_claim(claim)
    rows = (table or {}).get("rows") or []
    cols = [str(c).strip().lower() for c in (table or {}).get("columns") or []]
    if node is None or not rows:
        return None
    try:
        for r in rows:
            env = {c: _cell(v) for c, v in zip(cols, r)}
            if _eval(node, env) is not True:
                return False
        return True
    except (_Undecidable, TypeError, ZeroDivisionError, KeyError):
        return None


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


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
    """追加一条记录，返回文件里的行号（从 1 起）。文件一行一条 JSON。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    n = sum(1 for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()) if p.exists() else 0
    with p.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return n + 1


# 【与资产级同源】到此为止
# ═══════════════════════════════════════════════════════════════


CLAIM_DOC = """# 怎么记一笔数据检查

查数据用库访问能力执行 SQL（内网是 dbkit）。SQL 由你写、你执行；把结果原样存成文本文件
（表头一行 + 数据行；CSV、制表符、Markdown 表格都认），然后记一笔：

    python {skill_dir}/run.py --object-dir {对象目录} --stage log --purpose "这次检查想确认什么" --kind 引用完整性 --claim "orphan_cnt = 0" --sql "SELECT …" --result-file r.txt

- `--kind` 随手填一个词（引用完整性 / 基数 / 冗余一致性 / 唯一性 …），只用于展示
- `--assets` 这次检查涉及哪些表（资产名，逗号分隔，可省）
- `--claim` 一句能判真假的主张，工具按结果逐行算，全部为真才算「成立」；不写就只留证、不判
- 主张里的列名就是 SQL 结果的别名。数字、字符串、比较、and/or/not、加减乘除、括号、in 都认
- 让 SQL 返回一行数字，主张对着数字写，最不容易判不了。结果为空或列名对不上，工具会记「判不了」
- 写了 `data`（数据验证过）的信息，在它的 evidence 里引用检查编号（如 `O003`，成立或不成立都算）

对象级常见的写法（跨表，别忘带上各表的必带条件，如数据日期）：
    引用完整性    SELECT COUNT(*) AS orphan_cnt FROM dws.dwb_opp_plan_d p
                  LEFT JOIN dws.dwb_opp_info_d o ON p.opp_id = o.opp_id AND o.data_date = p.data_date
                  WHERE p.data_date = '2026-12-18' AND o.opp_id IS NULL
                  --claim "orphan_cnt = 0"
    基数          SELECT COUNT(*) AS no_child_cnt FROM dws.dwb_opp_info_d o
                  WHERE o.data_date = '2026-12-18' AND NOT EXISTS (SELECT 1 FROM dws.dwb_opp_plan_d p WHERE p.opp_id = o.opp_id)
                  --claim "no_child_cnt = 0"
    冗余一致性    SELECT SUM(CASE WHEN p.cust_id <> o.cust_id THEN 1 ELSE 0 END) AS diff_cnt FROM … JOIN …
                  --claim "diff_cnt = 0"
    唯一性        SELECT (SELECT COUNT(*) FROM (SELECT DISTINCT cust_id, data_date FROM t)) AS key_cnt,
                        (SELECT COUNT(*) FROM t) AS row_cnt            -- 两个数分别从原表算，别在同一个子查询里数两遍
                  --claim "key_cnt = row_cnt"
"""

# ── 关联列画像（只含事实）──

def key_columns(facts: dict) -> dict:
    """每张表要画像的列：出现在多张表里的同名列 + 这张表自己的粒度键。{资产名: [列名]}"""
    shared = {s["name"] for s in facts.get("shared_names") or []}
    out = {}
    for a in facts.get("assets") or []:
        names = []
        for c in a["columns"]:
            if (c["name"] in shared or c["in_grain"]) and c["name"] not in names:
                names.append(c["name"])
        out[a["name"]] = names
    return out


def build_profile_script(facts: dict) -> dict:
    """关联列画像：每张表每个关联列的行数、去重数、空值数。只带各表说明书里的必带条件，不含任何判断。"""
    stmts, skipped = [], []
    for a in facts["assets"]:
        if not a["table"]:
            skipped.append(a["name"])
            continue
        where = " AND ".join(f["condition"] for f in a["must_filters"] if f.get("condition"))
        where = f"\nWHERE {where}" if where else ""
        for col in key_columns(facts)[a["name"]]:
            stmts.append({
                "id": f"S{len(stmts) + 1:03d}", "kind": "key_column", "asset": a["name"], "column": col,
                "purpose": f"{a['name']}.{col}：行数、去重数、空值数",
                "sql": f"SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT {col}) AS distinct_cnt, "
                       f"SUM(CASE WHEN {col} IS NULL THEN 1 ELSE 0 END) AS null_cnt\nFROM {a['table']}{where}",
            })
    return {"schema_version": "1.0", "kind": "profile", "script_id": "profile_object",
            "generated_at": _now(), "statements": stmts, "skipped": skipped}


def render_script_sql(script: dict) -> str:
    ensure_readonly(script)
    lines = ["-- 关联列画像脚本：对象级数据验证的第一步",
             f"-- 生成时间：{script['generated_at']}",
             "-- 只有每张表每个关联列的行数、去重数、空值数，不含任何判断；每条语句带上该表的必带条件",
             "-- 条件里的占位符（如 <数据日期>）换成实际值再执行；用 dbkit 逐条执行，",
             "-- 把全部结果存进一个文件（每条语句一张表，表与表之间空一行），再 --stage log-profile --result-file 记下",
             ""]
    for s in script["statements"]:
        lines.append(f"-- [{s['id']}] {s['purpose']}")
        lines.append(s["sql"].rstrip() + ";")
        lines.append("")
    if script.get("skipped"):
        lines.append(f"-- 没有目标表、无法画像的表（说明书是旧版，没有加工事实）：{'、'.join(script['skipped'])}")
    return "\n".join(lines).rstrip() + "\n"


# ── 记录条目 ──

def make_profile(tables: list, script: dict = None, logged_at: str = "") -> dict:
    """画像结果（多条语句、每条一张表）→ 一条画像记录：每条语句一行，带上表与列。"""
    script = script or {}
    stmts = script.get("statements") or []
    rows = []
    for i, t in enumerate(tables):
        if not t.get("rows"):
            continue
        s = stmts[i] if i < len(stmts) else {}
        row = {"asset": s.get("asset", ""), "column": s.get("column", "")}
        row.update({str(c).strip().lower(): v for c, v in zip(t["columns"], t["rows"][0])})
        rows.append(row)
    if not rows:
        raise CheckError("画像结果为空：没有解析到任何数据行")
    return {"type": "profile", "script_id": script.get("script_id", ""), "rows": rows, "logged_at": logged_at or _now()}


def make_check(purpose: str, sql: str, tables: list, kind: str = "", claim: str = "", assets=None,
               scope: str = "", logged_at: str = "") -> dict:
    """模型自己的一次检查 → 记录条目（未判）。缺目的 / SQL / 结果、主张写法认不出时抛 CheckError。"""
    purpose, sql, claim = str(purpose or "").strip(), str(sql or "").strip(), str(claim or "").strip()
    if not purpose:
        raise CheckError("要写目的（--purpose）：这次检查想确认什么")
    if not sql:
        raise CheckError("要带 SQL 原文（--sql 或 --sql-file）")
    if not tables:
        raise CheckError("结果为空：没有解析到任何表（需要表头一行 + 数据行）")
    table = tables[0]
    names = claim_names(claim)
    if names:
        missing = [n for n in names if n.lower() not in {str(c).strip().lower() for c in table["columns"]}]
        if missing:
            raise CheckError(f"主张里的列 {missing} 不在结果里（结果的列：{', '.join(table['columns']) or '无'}）")
    return {"type": "check", "check_kind": str(kind or "").strip(), "assets": [str(a) for a in (assets or [])],
            "purpose": purpose, "scope": scope or "", "sql": sql, "claim": claim,
            "columns": table["columns"], "rows": table["rows"],
            "note": f"结果里有 {len(tables)} 张表，只对第一张判" if len(tables) > 1 else "",
            "logged_at": logged_at or _now()}


def _int(v):
    n = _num(v)
    return int(n) if n is not None and n.is_integer() else (n if n is not None else None)


def judge(entries: list) -> dict:
    """重算全部记录 → 证据。检查按记录顺序编号 O001…；坏记录隔离进 errors，不影响其余。"""
    checks, profile, errors = [], None, []
    for e in entries:
        cid = f"O{len(checks) + 1:03d}"
        if not isinstance(e, dict):
            errors.append({"id": cid, "error": "记录不是 JSON 对象"})
            continue
        if e.get("type") == "profile":
            try:
                profile = {"rows": [{"asset": r.get("asset", ""), "column": r.get("column", ""),
                                     "row_cnt": _int(r.get("row_cnt")), "distinct_cnt": _int(r.get("distinct_cnt")),
                                     "null_cnt": _int(r.get("null_cnt"))}
                                    for r in e.get("rows") or [] if isinstance(r, dict)],
                           "logged_at": e.get("logged_at", "")}
                if not profile["rows"]:
                    raise CheckError("画像结果为空：没有解析到任何数据行")
            except CheckError as ex:
                errors.append({"id": cid, "error": str(ex)})
            continue
        if e.get("type") != "check":
            errors.append({"id": cid, "error": "认不出类型的记录"})
            continue
        try:
            holds = evaluate_claim(e.get("claim", ""), {"columns": e.get("columns") or [], "rows": e.get("rows") or []}) \
                if e.get("claim") else None
        except CheckError as ex:
            errors.append({"id": cid, "error": str(ex)})
            continue
        checks.append({"id": cid, "kind": e.get("check_kind", ""), "assets": list(e.get("assets") or []),
                       "purpose": e.get("purpose", ""), "scope": e.get("scope", ""), "sql": e.get("sql", ""),
                       "claim": e.get("claim", ""), "columns": list(e.get("columns") or []),
                       "rows": list(e.get("rows") or []), "holds": holds, "note": e.get("note", ""),
                       "logged_at": e.get("logged_at", "")})
    return {"checks": checks, "profile": profile, "errors": errors}


def check_map(evidence: dict) -> dict:
    return {c["id"]: c for c in (evidence or {}).get("checks") or []}


def cited_ids(texts) -> list:
    """依据文本里引用的检查编号（O001…），去重、保序。"""
    out = []
    for t in texts if isinstance(texts, (list, tuple)) else ([texts] if texts else []):
        for m in re.findall(r"\bO\d{3}\b", str(t)):
            if m not in out:
                out.append(m)
    return out


def save_evidence(evidence: dict, work) -> Path:
    p = Path(work) / "data_evidence.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def load_evidence(work) -> dict:
    p = Path(work) / "data_evidence.json"
    if not p.exists():
        return {"checks": [], "profile": None, "errors": []}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"checks": [], "profile": None, "errors": []}
    return data if isinstance(data, dict) else {"checks": [], "profile": None, "errors": []}


def _n(v) -> str:
    return "未取到" if v is None else str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)


def render_verification_report(evidence: dict, object_name: str = "") -> str:
    checks = (evidence or {}).get("checks") or []
    profile = (evidence or {}).get("profile") or {}
    held = sum(1 for c in checks if c["holds"] is True)
    failed = sum(1 for c in checks if c["holds"] is False)
    L = [f"# 数据检查报告：{object_name}" if object_name else "# 数据检查报告", "",
         f"- 检查 {len(checks)} 笔" + (f"：成立 {held}｜不成立 {failed}｜其余只留证或判不了" if checks else "")]
    rows = profile.get("rows") or []
    L += ["", "## 关联列画像"]
    if rows:
        L += ["| 表 | 列 | 行数 | 去重数 | 空值数 |", "|---|---|---|---|---|"]
        L += [f"| {r.get('asset', '')} | {r.get('column', '')} | {_n(r.get('row_cnt'))} | {_n(r.get('distinct_cnt'))} | {_n(r.get('null_cnt'))} |"
              for r in rows]
    else:
        L.append("- 还没有记录关联列画像")
    L += ["", "## 检查记录"]
    if checks:
        L += ["| 编号 | 类型 | 涉及的表 | 目的 | 主张 | 结论 |", "|---|---|---|---|---|---|"]
        for c in checks:
            verdict = {True: "成立", False: "不成立",
                       None: "只留证，不判" if not c["claim"] else "判不了"}[c["holds"]]
            cell = lambda x: str(x if x is not None else "").replace("|", "｜").replace("\n", " ")  # noqa: E731
            L.append(f"| {c['id']} | {cell(c['kind'])} | {cell('、'.join(c['assets']))} | {cell(c['purpose'])} | "
                     f"{cell(c['claim'])} | {verdict} |")
    else:
        L.append("- 还没有记录任何数据检查")
    errors = (evidence or {}).get("errors") or []
    if errors:
        L += ["", "## 判不了的记录"]
        L += [f"- {e.get('id', '')}：{e.get('error', '')}" for e in errors]
    L.append("")
    return "\n".join(L)
