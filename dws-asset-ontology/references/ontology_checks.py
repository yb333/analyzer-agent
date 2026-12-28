#!/usr/bin/env python3
"""ontology_checks —— 查数据：记检查、算主张、留证（本体技能里「查」的这一侧）。

分工（用户定调）：确定性的动作、能完全准确反映现状的，交给脚本；判断归模型。所以：
    模型决定查什么、自己写 SQL、用库访问能力（内网是 dbkit）执行，然后记一笔：
        目的、SQL、原始结果、一句能判真假的主张（claim）
    工具不看 SQL 怎么写、不约定别名，只做两件确定性的事：
        按结果把主张算成 成立 / 不成立 / 判不了，并留档
        起草一份基础画像 SQL（行数 + 各列非空数/去重数/最小最大，纯统计），结果记下后逐列落事实

主张是一句对结果列的判断，工具逐行算，全部为真才算成立：
    key_cnt = row_cnt          diff_cnt = 0           null_cnt = 0
    v in ('个人', '企业')       p99_amt < 1000000      n > 0 and orphan_cnt = 0
    列名就是 SQL 里的结果别名；数字、字符串、比较、and/or/not、加减乘除、括号、in 都认。
    结果为空、列名对不上 → 判不了（如实记下，不猜）。不带主张的记录只留证，不判。

本技能不连库。本模块只依赖标准库，只读 /analyze 留下的知识草稿（从不改写它）。

对外：
    build_profile_script(dossier, dialect, scope)   基础画像 SQL（数据验证的第一步）
    render_script_sql(script) / ensure_readonly(script)
    parse_result_text(text)                         结果文本 → [{columns, rows}]
    evaluate_claim(claim, table)                    主张 → True / False / None
    make_check(dossier, purpose, sql, tables, …)    模型自己的一次检查 → 记录条目
    make_profile(tables, sql, scope)                画像结果 → 记录条目
    read_log / append_log                           data_log.jsonl
    judge(dossier, entries)                         整体重算 → dossier["data_evidence"]
    check_map / holds_on / cited_ids / actual_values / grain_status
    field_flags / render_verification_report

Author: 院博
"""

from __future__ import annotations

import ast
import csv
import hashlib
import io
import json
import operator
import re
from datetime import datetime
from pathlib import Path

PROFILE_CHUNK = 20   # 列画像每条语句聚合多少列（132 列 → 7 条）

_FIELD_METRIC_RE = re.compile(r"^(F\d{3})_(notnull|distinct|min|max)$", re.IGNORECASE)
_CITATION_RE = re.compile(r"\bC(\d{3})\b")

CLAIM_DOC = """# 怎么记一笔数据检查

查数据用库访问能力执行 SQL（内网是 dbkit）。SQL 由你写、你执行；把结果原样存成文本文件
（表头一行 + 数据行；CSV、制表符、竖线、Markdown 表格都认；dbkit 输出末尾的 `_N rows in … ms_` 脚注、BOM、
表格边框会自动丢掉），然后记一笔：

    python {skill_dir}/run.py --asset-dir {资产目录} --stage log --purpose "这次检查想确认什么" --kind 唯一性 --fields F001,F128 --claim "key_cnt = row_cnt" --sql "SELECT …" --result-file r.txt

- `--kind` 随手填一个词（唯一性 / 非空 / 取值 / 重算 / 分布…），只用于展示
- `--fields` 这次检查涉及哪些列（编号或列名，可省）
- `--claim` 一句能判真假的主张：不写函数就是工具按结果逐行算、全部为真才算「成立」；不写就只留证、不判
- 主张里的列名就是 SQL 结果的别名。数字、字符串、比较、and/or/not、加减乘除、括号、in 都认
- 结果是多行也不用改成一行：按列汇总再比写 `max(orphan_rate) < 0.01`、`sum(diff_cnt) = 0`、`count(v) = 4`、
  `distinct(v) = 3`、`count_rows() = 0`；按行判写 `all(cnt > 0)`、`any(status = '失败')`
- 让 SQL 返回一行数字，主张对着数字写，最不容易判不了。结果为空或列名对不上，工具会记「判不了」
- 写了 `data`（数据验证过）的信息，在它的 evidence 里引用检查编号（如 `C003`，成立或不成立都算）

常见写法：
    唯一性        SELECT (SELECT COUNT(*) FROM (SELECT DISTINCT cust_id, data_date FROM t)) AS key_cnt,
                        (SELECT COUNT(*) FROM t) AS row_cnt            -- 两个数分别从原表算，别在同一个子查询里数两遍
                  --claim "key_cnt = row_cnt"
    非空          SELECT SUM(CASE WHEN col IS NULL THEN 1 ELSE 0 END) AS null_cnt FROM t
                  --claim "null_cnt = 0"
    实际取值      SELECT col AS v, COUNT(*) AS n FROM t GROUP BY col      -- 多行结果：每个取值都要在名单里
                  --claim "v in ('个人', '企业')"
    多行再汇总    SELECT stage_code, COUNT(*) AS n FROM t GROUP BY stage_code   -- 按列汇总：最多的一组不超过 60%
                  --claim "max(n) / sum(n) < 0.6"
    按定义重算    SELECT SUM(CASE WHEN ABS(a - (b + c)) > 0.01 THEN 1 ELSE 0 END) AS diff_cnt FROM t
                  --claim "diff_cnt = 0"
    引用完整性    SELECT COUNT(*) AS orphan_cnt FROM t LEFT JOIN dim d ON t.k = d.k WHERE d.k IS NULL
                  --claim "orphan_cnt = 0"
"""


class CheckError(ValueError):
    """检查记录不合形（缺目的/SQL/结果、字段不存在、主张写法认不出）。调用方打印后 exit 2。"""


# ═══════════════════════════════════════════════════════════════
# 基础画像 SQL（只含事实）
# ═══════════════════════════════════════════════════════════════

def build_profile_script(dossier: dict, dialect: str = "", scope: str = "") -> dict:
    """基础画像：行数 + 全列的非空数/去重数/最小最大。不含粒度、取值等任何带判断的查询。"""
    a = dossier["asset"]
    target = a["target_full"]
    dialect = dialect or dossier.get("provenance", {}).get("dialect") or "dws"
    where = f"\nWHERE {scope}" if scope else ""
    stmts = [{"id": "S001", "kind": "rows", "check": "row_count",
              "purpose": "范围内的总行数",
              "sql": f"SELECT COUNT(*) AS row_cnt\nFROM {target}{where}"}]
    for i in range(0, len(dossier["fields"]), PROFILE_CHUNK):
        chunk = dossier["fields"][i:i + PROFILE_CHUNK]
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
            "purpose": f"列画像：{chunk[0]['name']} … {chunk[-1]['name']}",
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
    """给人看的清单：注释 + 全部语句。真正要执行的是 write_script_files 落下的每条一个文件（只认单条语句的工具用那个）。"""
    ensure_readonly(script)
    lines = [f"-- {script['kind']} 脚本：{script['target']}",
             f"-- 方言：{script['dialect']}｜范围：{script['scope'] or '全表'}｜生成时间：{script['generated_at']}",
             "-- 这只是清单；逐条执行的文件在同目录的 profile/ 下（每个文件一条语句，可直接交给 dbkit 这类只认单条语句的工具），",
             "-- 结果按编号存成 profile/results/编号.txt，再 --stage log-profile --result-file profile/results 记下",
             ""]
    for s in script["statements"]:
        lines.append(f"-- [{s['id']}] {s['purpose']}")
        lines.append(s["sql"].rstrip() + ";")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
def write_script_files(script: dict, folder) -> list:
    """每条语句一个文件：只有语句本身（第一行就是 SELECT，不带注释、不带分号）——给只认单条语句的库访问工具直接执行。"""
    ensure_readonly(script)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for i, s in enumerate(script["statements"], 1):
        p = folder / f"{i:02d}_{re.sub(r'[^A-Za-z0-9_.-]+', '_', str(s['id']))[:60]}.sql"
        p.write_text(s["sql"].strip() + "\n", encoding="utf-8")
        out.append(p)
    return out



# ═══════════════════════════════════════════════════════════════
# 结果文本解析
# ═══════════════════════════════════════════════════════════════

def _split_row(line: str) -> list:
    """一行结果 → 各列：制表符分隔 > 竖线分隔（带不带两侧的竖线都认）> CSV。"""
    s = line.strip().lstrip("\ufeff")
    if "\t" in s:
        return [c.strip() for c in s.split("\t")]
    if "|" in s:
        return [c.strip() for c in s.strip("|").split("|")]
    return [c.strip() for c in next(csv.reader(io.StringIO(s)))]



def parse_result_text(text: str) -> list:
    """结果文本 → [{columns, rows}]。表头一行 + 数据行；CSV / 制表符 / 竖线 / Markdown 表格；空行分表。

    自动丢掉的：BOM、库客户端的脚注与状态行、表格边框行——它们不会被当成一张表或一行数据。
    """
    tables, block = [], []
    for raw in str(text or "").lstrip("\ufeff").splitlines():
        if not raw.strip():
            if block:
                tables.append(block)
                block = []
            continue
        if _RULE_RE.match(raw) or _NOISE_RE.match(raw) or (re.fullmatch(r"\s*\|?[\s:\-|]+\|?\s*", raw) and "-" in raw):
            continue                               # Markdown 表格的分隔行（|---|---:|）与各种脚注、边框：跳过，不分表
        block.append(raw)
    if block:
        tables.append(block)
    out = []
    for lines in tables:
        rows = [_split_row(l) for l in lines]
        header, body = rows[0], rows[1:]
        out.append({"columns": [c.strip().lstrip("\ufeff") for c in header], "rows": body})
    return out

# 不属于结果的行：库客户端的脚注与状态行（dbkit 的 `_1 rows in 456 ms_`、psql 的 `(3 rows)`、`Time: …`）。剥掉 Markdown 的斜体记号后再认
_NOISE_RE = re.compile(r"^\s*[_*]*\s*(\(?\d+\s+rows?\b.*|\d+\s+rows?\s+affected.*|\(?time:\s.*|duration:\s.*)\s*[_*]*\s*$",
                       re.IGNORECASE)
_RULE_RE = re.compile(r"^\s*[+|]*[-+|=]{3,}[+|]*\s*$")                  # 表格边框：+----+----+、|---|---:|、---+---



def parse_result_file(path) -> list:
    return parse_result_text(Path(path).read_text(encoding="utf-8-sig", errors="replace"))



# ═══════════════════════════════════════════════════════════════
# 主张：模型写一句，工具算真假
# ═══════════════════════════════════════════════════════════════

_ALLOWED = (ast.Expression, ast.BoolOp, ast.And, ast.Or, ast.UnaryOp, ast.Not, ast.Compare,
            ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.FloorDiv,
            ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn,
            ast.Constant, ast.Name, ast.Load, ast.Tuple, ast.List, ast.Call)

_AGG_FNS = ("max", "min", "sum", "count", "distinct", "count_rows", "all", "any")   # 多行结果上能用的函数

_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.Div: operator.truediv, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv}
_CMPOPS = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le,
           ast.Gt: operator.gt, ast.GtE: operator.ge,
           ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b}
_CLAIM_WORDS = ("只能写列名、数字、字符串、比较、and/or/not、加减乘除、括号、in，"
                "以及多行结果上的 max(列) / min(列) / sum(列) / count(列) / distinct(列) / count_rows() / all(…) / any(…)")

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
        if isinstance(node, ast.Call):
            fn = node.func.id.lower() if isinstance(node.func, ast.Name) else ""
            if fn not in _AGG_FNS or node.keywords or len(node.args) != (0 if fn == "count_rows" else 1):
                raise CheckError(f"主张 {claim!r} 里的函数只能写 max(列) / min(列) / sum(列) / count(列) / distinct(列) / "
                                 "count_rows() / all(…) / any(…)")
            continue
        if not isinstance(node, _ALLOWED):
            raise CheckError(f"主张 {claim!r} {_CLAIM_WORDS}")
    return tree.body



def claim_names(claim: str) -> list:
    node = compile_claim(claim)
    if node is None:
        return []
    calls = {id(n.func) for n in ast.walk(node) if isinstance(n, ast.Call)}   # max(列) 里的 max 是函数，不是列
    return sorted({n.id for n in ast.walk(node) if isinstance(n, ast.Name) and id(n) not in calls})



class _Undecidable(Exception):
    """主张里用到的值取不到（列不在结果里、单元是空值）：这一行判不了。"""
def _agg(node: ast.Call, rows: list):
    """多行结果上的汇总：max / min / sum / count / distinct 对一列（或逐行的表达式）算，count_rows 数行数，all / any 逐行判。"""
    fn = node.func.id.lower()
    if fn == "count_rows":
        return len(rows)
    arg = node.args[0]
    if fn in ("all", "any"):
        verdicts = []
        for env in rows:
            try:
                verdicts.append(_eval(arg, env, rows) is True)
            except _Undecidable:
                verdicts.append(None)
        if fn == "all":
            return False if False in verdicts else (None if None in verdicts else True)
        return True if True in verdicts else (None if None in verdicts else False)
    vals = []
    for env in rows:
        try:
            v = env.get(arg.id.lower(), _Missing) if isinstance(arg, ast.Name) else _eval(arg, env, rows)
        except _Undecidable:
            continue
        if v is not _Missing and v is not None:
            vals.append(v)
    if fn == "count":
        return len(vals)
    if fn == "distinct":
        return len(set(vals))
    if not vals:
        raise _Undecidable(fn)
    return {"max": max, "min": min, "sum": sum}[fn](vals)



def _eval(node, env, rows=None):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        v = env.get(node.id.lower(), _Missing)
        if v is _Missing or v is None:
            raise _Undecidable(node.id)
        return v
    if isinstance(node, (ast.Tuple, ast.List)):
        return [_eval(e, env, rows) for e in node.elts]
    if isinstance(node, ast.UnaryOp):
        return not _eval(node.operand, env, rows)
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            return all(_eval(v, env, rows) is True for v in node.values)
        return any(_eval(v, env, rows) is True for v in node.values)
    if isinstance(node, ast.BinOp):
        return _BINOPS[type(node.op)](_eval(node.left, env, rows), _eval(node.right, env, rows))
    if isinstance(node, ast.Call):
        return _agg(node, rows or [env])
    left = _eval(node.left, env, rows)
    for op, right_node in zip(node.ops, node.comparators):
        right = _eval(right_node, env, rows)
        ok = _CMPOPS[type(op)](left, right)
        if ok is not True:
            return ok
        left = right
    return True



def evaluate_claim(claim: str, table: dict):
    """主张对着一张表算：不写函数就是逐行都成立才算 True（有一行为假 → False）；写了 max() / all() 这类函数就按整张表算。判不了 → None。

    判不了：没有主张、结果没有数据行、主张里的列不在结果里、数与字符串相比较之类算不动的。
    """
    node = compile_claim(claim)
    rows = (table or {}).get("rows") or []
    cols = [str(c).strip().lower() for c in (table or {}).get("columns") or []]
    if node is None or not rows:
        return None
    envs = [{c: _cell(v) for c, v in zip(cols, r)} for r in rows]
    try:
        for env in envs:
            res = _eval(node, env, envs)
            if res is None:                      # all(…) 这类汇总里有一行判不了、又没有假行
                return None
            if res is not True:
                return False
        return True
    except (_Undecidable, TypeError, ZeroDivisionError, KeyError):
        return None



# ═══════════════════════════════════════════════════════════════
# 记录条目
# ═══════════════════════════════════════════════════════════════

def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _resolve_fields(dossier: dict, fields) -> list:
    """字段参数（编号或列名）→ 字段编号列表。认不出抛 CheckError。"""
    by_id = {f["id"]: f for f in dossier["fields"]}
    by_name = {f["name"]: f["id"] for f in dossier["fields"]}
    out = []
    for x in fields or []:
        key = str(x or "").strip()
        fid = key.upper() if key.upper() in by_id else by_name.get(key.lower())
        if not fid:
            raise CheckError(f"字段 {x!r} 在知识草稿里不存在（可填编号 F001 或列名）")
        if fid not in out:
            out.append(fid)
    return out


def make_check(dossier: dict, purpose: str, sql: str, tables: list, fields=None, kind: str = "",
               claim: str = "", scope: str = "", logged_at: str = "") -> dict:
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
    return {
        "type": "check", "check_kind": str(kind or "").strip(), "fields": _resolve_fields(dossier, fields),
        "purpose": purpose, "scope": scope or "", "sql": sql, "claim": claim,
        "columns": table["columns"], "rows": table["rows"],
        "note": f"结果里有 {len(tables)} 张表，只对第一张判" if len(tables) > 1 else "",
        "logged_at": logged_at or _now(),
    }


def make_profile(tables: list, sql: str = "", scope: str = "", logged_at: str = "") -> dict:
    """基础画像的结果（多条语句、每条一张表）→ 一条画像记录：并成一行宽表。"""
    merged_cols, merged_vals, seen = [], [], set()
    for t in tables:
        if not t["rows"]:
            continue
        for c, v in zip(t["columns"], t["rows"][0]):
            if str(c).strip().lower() in seen:
                continue
            seen.add(str(c).strip().lower())
            merged_cols.append(c)
            merged_vals.append(v)
    if not merged_cols:
        raise CheckError("画像结果为空：没有解析到任何数据行")
    return {"type": "profile", "scope": scope or "", "sql": str(sql or "").strip(),
            "columns": merged_cols, "rows": [merged_vals], "logged_at": logged_at or _now()}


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


# ═══════════════════════════════════════════════════════════════
# 整体重算
# ═══════════════════════════════════════════════════════════════

def _fact(v, numeric: bool):
    """画像事实值：计数与数值列的最小最大转成数字，文本/日期列的最小最大保留原文。

    结果可能来自库的直接返回（数字）也可能来自模型记下的结果文本（字符串），统一成同一种形态。
    """
    if numeric:
        n = _num(v)
        if n is not None:
            return int(n) if n.is_integer() else n
    return v


def fingerprint(entry: dict, prefix: str = "") -> str:
    """一笔检查的内容指纹：类型、目的、SQL、主张（空白归一）。同一笔检查不管记几次、排在第几位，指纹都一样。"""
    text = prefix + "|".join(" ".join(str(entry.get(k) or "").split()) for k in ("check_kind", "purpose", "sql", "claim"))
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def _id_factory(ids: dict, letter: str):
    """编号按内容派生：见过的指纹沿用原编号；新指纹取当前最大号 +1——删掉的检查编号不复用，模型引用的编号不会错位。"""
    counter = [max([int(v[1:]) for v in ids.values() if re.fullmatch(letter + r"\d{3,}", str(v))] or [0])]

    def get(entry: dict, prefix: str = "") -> str:
        fp = fingerprint(entry, prefix)
        if fp not in ids:
            counter[0] += 1
            ids[fp] = f"{letter}{counter[0]:03d}"
        return ids[fp]
    return get
def judge(dossier: dict, entries: list, known: dict = None) -> dict:
    """按记录整体重算 → dossier["data_evidence"]（可重复执行；只认最近一次画像）。

    data_evidence = {
      checks:  [{id: C001, check_kind, fields, purpose, sql, claim, columns, rows, holds, note}],
      profile: {rows, columns_profiled, logged_at} | None,
      fields:  {Fxxx: {notnull, distinct, min, max, null_rate}}（来自画像）,
      errors:  [{id, error}],
      ids:     {内容指纹: 编号}（编号按内容派生，见 _id_factory；删掉的检查编号不复用）
    }
    同一笔检查在记录里出现多次，只留最近的一次、编号不变。
    """
    known = dict(known if known is not None else (dossier.get("data_evidence") or {}).get("ids") or {})
    de = {"checks": [], "profile": None, "rows": None, "fields": {}, "errors": [], "ids": known}
    cid = _id_factory(known, "C")
    by_fp = {}
    kinds = {f["id"]: f.get("type_kind") for f in dossier.get("fields") or []}
    for e in entries:
        error = ""
        try:
            if e.get("type") == "profile":
                table = {"columns": e.get("columns") or [], "rows": e.get("rows") or []}
                if not table["rows"]:
                    raise CheckError("画像记录没有数据行")
                row = {str(k).lower(): v for k, v in zip(table["columns"], table["rows"][0])}
                rows, picked = _fact(row.get("row_cnt"), True), 0
                de["fields"] = {}
                for key, val in row.items():
                    m = _FIELD_METRIC_RE.match(key)
                    if m:
                        fid, metric = m.group(1).upper(), m.group(2).lower()
                        numeric = metric in ("notnull", "distinct") or kinds.get(fid) == "number"
                        de["fields"].setdefault(fid, {})[metric] = _fact(val, numeric)
                        picked += 1
                de["profile"] = {"rows": rows, "columns_profiled": picked, "logged_at": e.get("logged_at", "")}
                de["rows"] = rows
                continue
            entry = {"id": cid(e), **{k: e.get(k) for k in
                    ("check_kind", "fields", "purpose", "scope", "sql", "claim", "columns", "rows",
                     "note", "logged_at")}}
            entry["fields"] = list(entry["fields"] or [])
            entry["holds"] = evaluate_claim(entry["claim"] or "", {"columns": entry["columns"] or [],
                                                                   "rows": entry["rows"] or []})
            if entry["claim"] and entry["holds"] is None and not entry["note"]:
                entry["note"] = "结果为空，判不了" if not entry["rows"] else \
                "主张算不动（列名对不上、单元是空值、或数与字符串比较），判不了"
            by_fp[fingerprint(entry)] = entry
        except CheckError as ex:      # 单条坏记录不拖垮整体
            error = str(ex)
        except Exception as ex:
            error = f"{type(ex).__name__}: {ex}"
        if error:
            de["errors"].append({"id": cid(e if isinstance(e, dict) else {}, "error"), "error": error})
    de["checks"] = list(by_fp.values())
    rows = de.get("rows")
    if rows:
        for fe in de["fields"].values():
            nn = _num(fe.get("notnull"))
            if nn is not None:
                fe["null_rate"] = round(max(0.0, 1 - nn / rows), 4)
    dossier["data_evidence"] = de
    return de


# ── 说明书这一侧问「有没有数据支撑」──

def check_map(dossier: dict) -> dict:
    return {c["id"]: c for c in ((dossier.get("data_evidence") or {}).get("checks") or [])}


def holds_on(dossier: dict, ids) -> bool:
    """恰好针对这组列的检查里，有没有成立的。"""
    want = {i for i in (ids or []) if i}
    return bool(want) and any(c.get("holds") is True and set(c.get("fields") or []) == want
                              for c in check_map(dossier).values())


def cited_ids(texts) -> list:
    """一段或几段依据文本里引用的检查编号（C003），按出现顺序去重。"""
    out = []
    for t in (texts if isinstance(texts, (list, tuple)) else [texts]):
        for m in _CITATION_RE.finditer(str(t or "")):
            cid = f"C{m.group(1)}"
            if cid not in out:
                out.append(cid)
    return out


def actual_values(dossier: dict, fid: str) -> list:
    """这一列记过的实际取值：恰好针对这一列的检查里，结果中叫 v / value / 列名 的那一列（最多 20 个）。"""
    col = next((f["name"] for f in dossier.get("fields") or [] if f["id"] == fid), "")
    out = []
    for c in check_map(dossier).values():
        if list(c.get("fields") or []) != [fid] or not c.get("rows"):
            continue
        cols = [str(x).strip().lower() for x in c.get("columns") or []]
        idx = next((i for i, x in enumerate(cols) if x in ("v", "value", col)), None)
        if idx is None:
            continue
        for r in c["rows"]:
            v = str(r[idx]).strip() if idx < len(r) else ""
            if v and v.lower() != "null" and v not in out:
                out.append(v)
            if len(out) >= 20:
                return out
    return out


def grain_status(dossier: dict, grain_ids) -> dict:
    """所声明的粒度键有没有被数据验证：恰好针对这组列、带主张的检查，最近一次的结论。"""
    want = {i for i in (grain_ids or []) if i}
    if not want:
        return {"done": False, "holds": None, "check_id": None}
    hits = [c for c in check_map(dossier).values()
            if set(c.get("fields") or []) == want and c.get("claim")]
    if not hits:
        return {"done": False, "holds": None, "check_id": None}
    last = hits[-1]
    return {"done": last["holds"] is not None, "holds": last["holds"], "check_id": last["id"]}


def field_flags(dossier: dict) -> dict:
    """按基础画像给每列打形态标记（恒空/常量/二值/单列唯一）。没记画像或行数未知时不打。"""
    de = dossier.get("data_evidence") or {}
    rows = de.get("rows")
    out = {}
    if not rows:
        return out
    for f in dossier["fields"]:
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


def _names(dossier: dict, ids) -> str:
    by = {f["id"]: f["name"] for f in dossier["fields"]}
    return ", ".join(by.get(i, i) for i in (ids or [])) or "—"


def _first_row_text(c: dict, limit: int = 120) -> str:
    cols, rows = c.get("columns") or [], c.get("rows") or []
    if not rows:
        return ""
    text = ", ".join(f"{k}={v}" for k, v in zip(cols, rows[0]))
    if len(rows) > 1:
        text += f" …（共 {len(rows)} 行）"
    return text if len(text) <= limit else text[:limit] + "…"


def _holds_text(c: dict) -> str:
    h = c.get("holds")
    if not c.get("claim"):
        return "只留证，不判"
    if h is True:
        return f"成立（{_first_row_text(c)}）"
    if h is False:
        return f"不成立（{_first_row_text(c)}）"
    return f"判不了（{c.get('note') or '—'}）"


def render_verification_report(dossier: dict, grain_ids=None) -> str:
    """数据检查报告 markdown：画像、粒度键、检查记录、画像里的事实、判不了的记录。"""
    de = dossier.get("data_evidence") or {}
    checks = de.get("checks") or []
    gs = grain_status(dossier, grain_ids)
    grain_text = {True: f"成立（{gs['check_id']}）", False: f"不成立（{gs['check_id']}）",
                  None: "未检查" if not gs["done"] else "判不了"}[gs["holds"]]
    lines = ["# 数据检查报告", "",
             f"- 画像：行数 {_fmt(de.get('rows'))}" + (f"｜{de['profile']['columns_profiled']} 个列指标"
                                                       if de.get("profile") else "（没记画像）"),
             f"- 粒度键（{_names(dossier, grain_ids)}）：{grain_text}" if grain_ids else "- 粒度键：说明书里还没声明",
             f"- 检查 {len(checks)} 笔：成立 {sum(1 for c in checks if c.get('holds') is True)}｜"
             f"不成立 {sum(1 for c in checks if c.get('holds') is False)}｜"
             f"其余只留证或判不了", "", "## 检查记录"]
    if checks:
        lines.append("| 编号 | 类型 | 字段 | 目的 | 主张 | 结论 |")
        lines.append("|---|---|---|---|---|---|")
        for c in checks:
            lines.append(f"| {c['id']} | {c.get('check_kind') or '—'} | {_names(dossier, c.get('fields'))} | "
                         f"{c.get('purpose') or '—'} | `{c.get('claim') or '—'}` | {_holds_text(c)} |")
    else:
        lines.append("- 还没有记录任何数据检查")
    lines += ["", "## 基础画像里的事实"]
    flags = field_flags(dossier)
    if flags:
        for key, label in (("all_null", "恒空列"), ("constant", "常量列"), ("binary", "二值列")):
            names = [f["name"] for f in dossier["fields"] if flags.get(f["id"]) == key]
            if names:
                lines.append(f"- {label}：{', '.join(names)}")
        high_null = [f"{f['name']}（{(de.get('fields', {}).get(f['id'], {}) or {}).get('null_rate', 0):.0%}）"
                     for f in dossier["fields"]
                     if ((de.get("fields", {}).get(f["id"], {}) or {}).get("null_rate") or 0) >= 0.5
                     and flags.get(f["id"]) != "all_null"]
        if high_null:
            lines.append(f"- 空值过半的列：{', '.join(high_null)}")
    else:
        lines.append("- 没有基础画像记录：用 dbkit 跑 profile.sql，--stage log-profile 记下")
    undecidable = [c for c in checks if c.get("claim") and c.get("holds") is None]
    if undecidable or de.get("errors"):
        lines += ["", "## 判不了的记录"]
        lines += [f"- {c['id']}：{c.get('note')}" for c in undecidable]
        lines += [f"- {e['id']}：{e['error']}" for e in de.get("errors") or []]
    lines.append("")
    return "\n".join(lines)
