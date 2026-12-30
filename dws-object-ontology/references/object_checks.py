#!/usr/bin/env python3
"""object_checks —— 对象级的数据检查：指向检查脚本、记账、主张求值、报告。

与资产级（dws-asset-ontology/references/ontology_checks.py）是同一套办法：模型写 SQL、写一句主张，工具按结果算真假。
两个技能各自独立安装、互不 import，所以「结果怎么读、主张怎么写、日志怎么记」这一段是从资产级**原样拷贝**的
（标了【与资产级同源】的区间，一个字都没改）；tests/test_object_checks.py 守着两份必须逐字一致——
主张的写法只能有一套，模型在两个技能里学到的习惯才不会打架。

    build_profile_script(net, facts, prev)   指向检查：每个对象一条语句、每组指向一行
    make_check / judge(entries, script)      记录（模型自己的检查 / 语句结果）→ 证据（检查编号 O001…，每个指向一行）
    render_verification_report               检查报告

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


# ═══════════════════════════════════════════════════════════════
# 【与资产级同源】以下区间原样拷贝自 ontology_checks.py，不要在这里单方面修改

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


def _is_rule(line: str) -> bool:
    """表格边框行：+----+----+、|---|---:|、---+---、Markdown 的分隔行。"""
    return bool(_RULE_RE.match(line) or (re.fullmatch(r"\s*\|?[\s:\-|]+\|?\s*", line) and "-" in line))


def _detect_delimiter(text: str) -> str:
    """按第一条正文行认分隔符（跳过边框和脚注）：制表符 > 竖线 > 逗号。整个文件按这一种读。"""
    for line in str(text or "").replace("\r\n", "\n").split("\n"):
        if line.strip() and not _is_rule(line) and not _NOISE_RE.match(line):
            return "\t" if "\t" in line else ("|" if "|" in line else ",")
    return ","


def _records(text: str, d: str) -> list:
    """结果文本 → 一条条记录，每条是各列的单元（空行是空记录 []，分表要用）。

    引号里的换行不算行尾——带多行文本的结果（如 MAX(备注)）照样一条记录是一行。引号只在单元开头才算引号
    （`5" 管径` 这种落在单元中间的照原样留）；成对的 `""` 是一个引号。单元两端的空白去掉；竖线表两侧的空栏去掉。
    """
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    recs, cells, buf = [], [], []
    quoted, at_start, i, n = False, True, 0, len(text)

    def end_cell():
        cells.append("".join(buf).strip())
        del buf[:]

    def end_record():
        end_cell()
        if d == "|":                                   # | a | b | 两侧的空栏
            if cells and not cells[0]:
                cells.pop(0)
            if cells and not cells[-1]:
                cells.pop()
        recs.append(list(cells))
        del cells[:]

    while i < n:
        ch = text[i]
        if quoted:
            if ch == '"':
                if text.startswith('""', i):
                    buf.append('"')
                    i += 2
                    continue
                quoted = False
            else:
                buf.append(ch)
            i += 1
            continue
        if ch == '"' and at_start:
            quoted = True
        elif ch == "\n":
            end_record()
            at_start = True
            i += 1
            continue
        elif ch == d:
            end_cell()
            at_start = True
            i += 1
            continue
        else:
            buf.append(ch)
            at_start = ch.isspace()
            i += 1
            continue
        at_start = False
        i += 1
    if buf or cells or (text and not text.endswith("\n")):
        end_record()
    return recs


def _json_tables(text: str) -> list:
    """dbkit 的 JSON 结果 → [{columns, rows}]（可能带 error / truncated）。不是 JSON 就返回 []，让文本解析接手。

    认两种形状：{ok, data: [{列: 值}, …], columns: [列名, …]}（dbkit 的外壳；columns 定列序，没有就用第一行的键）；
    [{列: 值}, …]（没有外壳）。ok=false 记成 error；count 比 data 的行数多 = 结果被截断，记成 truncated——
    宁可让人缩小范围重跑，也不拿半截结果当证据。
    """
    s = str(text or "").strip().lstrip("\ufeff")
    if not s or s[0] not in "{[":
        return []
    try:
        doc = json.loads(s)
    except ValueError:
        return []
    wrapped = isinstance(doc, dict)
    if wrapped and (doc.get("ok") is False or not isinstance(doc.get("data"), list)):
        if doc.get("ok") is False:
            msg = doc.get("error") or doc.get("message") or doc.get("msg") or "dbkit 返回 ok=false"
            return [{"columns": [], "rows": [], "error": str(msg)}]
        return []
    data = doc["data"] if wrapped else doc
    rows_in = [r for r in data if isinstance(r, dict)]
    columns = [str(c) for c in doc.get("columns") or []] if wrapped and isinstance(doc.get("columns"), list) else []
    for r in rows_in:                                   # 没给 columns：按各行出现的键补齐，先出现的在前
        for k in r:
            if k not in columns:
                columns.append(str(k))
    table = {"columns": columns, "rows": [[r.get(c) for c in columns] for r in rows_in]}
    count = doc.get("count") if wrapped else None
    if isinstance(count, int) and not isinstance(count, bool) and count > len(rows_in):
        table["truncated"] = count
    return [table]


def parse_result_text(text: str) -> list:
    """结果 → [{columns, rows}]。先认 JSON（dbkit 的 {ok, data, columns} 或对象数组——稳定、带类型、不怕多行文本）；
    认不出再按文本解析：表头一行 + 数据行；CSV / 制表符 / 竖线 / Markdown 表格；空行分表。

    自动丢掉的：BOM、库客户端的脚注与状态行、表格边框行——它们不会被当成一张表或一行数据。
    JSON 结果可能带两个标记：error（dbkit 报了 ok=false）、truncated（count 比返回的行数多——结果被截断）。
    """
    tables = _json_tables(text)
    if tables:
        return tables
    d = _detect_delimiter(text)
    tables, block = [], []
    for rec in _records(text, d):
        if not rec or not "".join(rec).strip():
            if block:
                tables.append(block)
                block = []
            continue
        if _is_rule(d.join(rec)) or _NOISE_RE.match(d.join(rec)):
            continue                               # Markdown 表格的分隔行（|---|---:|）与各种脚注、边框：跳过，不分表
        block.append(rec)
    if block:
        tables.append(block)
    return [{"columns": [c.lstrip("\ufeff") for c in rows[0]], "rows": rows[1:]} for rows in tables]


# 不属于结果的行：库客户端的脚注与状态行（dbkit 的 `_1 rows in 456 ms_`、psql 的 `(3 rows)`、`Time: …`）。剥掉 Markdown 的斜体记号后再认
_NOISE_RE = re.compile(r"^\s*[_*]*\s*(\(?\d+\s+rows?\b.*|\d+\s+rows?\s+affected.*|\(?time:\s.*|duration:\s.*)\s*[_*]*\s*$",
                       re.IGNORECASE)


_RULE_RE = re.compile(r"^\s*[+|]*[-+|=]{3,}[+|]*\s*$")                  # 表格边框：+----+----+、|---|---:|、---+---


def parse_result_file(path) -> list:
    return parse_result_text(Path(path).read_text(encoding="utf-8-sig", errors="replace"))


_ALLOWED = (ast.Expression, ast.BoolOp, ast.And, ast.Or, ast.UnaryOp, ast.Not, ast.Compare,
            ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.FloorDiv,
            ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn,
            ast.Constant, ast.Name, ast.Load, ast.Tuple, ast.List, ast.Call)


_AGG_FNS = ("max", "min", "sum", "count", "distinct", "count_rows", "all", "any")   # 多行结果上能用的函数


_ROW_FNS = ("is_null", "not_null", "isnull", "notnull")                              # 逐行的判空函数（x is null 也认）


_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
           ast.Div: operator.truediv, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv}


_CMPOPS = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le,
           ast.Gt: operator.gt, ast.GtE: operator.ge,
           ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b}


_CLAIM_WORDS = ("只能写列名、数字、字符串、比较、and/or/not、加减乘除、括号、in、is null / is not null，"
                "以及多行结果上的 max(列) / min(列) / sum(列) / count(列) / distinct(列) / count_rows() / all(…) / any(…)")


_Missing = object()


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _cell(v):
    """结果单元 → 数 / 布尔 / 字符串；空与 NULL 类写法 → None。JSON 来的值带着类型，原样用；文本来的从字符串认。"""
    if v is None or isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return v
    s = str(v).strip()
    if s == "" or s.upper() in ("NULL", "\\N", "N/A"):
        return None
    n = _num(s)
    return int(n) if n is not None and n.is_integer() and re.fullmatch(r"-?\d+", s) else (n if n is not None else s)


def _is_word(ch: str) -> bool:
    return ch.isalnum() or ch == "_" or ord(ch) > 127


def _normalize_claim(text: str) -> str:
    """迁就 SQL 的习惯写法：单独的 = 当相等，<> 当不等，`x is null` / `x is not null` 当判空函数（引号里的内容不动）。"""
    out, quote = [], ""
    i, atom, parens = 0, 0, []        # atom：out 里当前操作数的起点（is null 要找它前面的那个操作数）；parens：括号起点
    n = len(text)
    while i < n:
        ch = text[i]
        if quote:
            out.append(ch)
            if ch == quote:
                quote = ""
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            i += 1
            continue
        if ch == "(":
            parens.append(len(out))
            out.append(ch)
            i += 1
            continue
        if ch == ")":
            atom = parens.pop() if parens else max(len(out) - 1, 0)
            out.append(ch)
            i += 1
            continue
        if text.startswith("<>", i):
            out.append("!=")
            i += 2
            continue
        if ch == "=" and not (out and out[-1] in "=!<>") and not text.startswith("==", i):
            out.append("==")
            i += 1
            continue
        if ch in "iI" and text[i:i + 2].upper() == "IS" and i + 2 < n and text[i + 2].isspace():
            m = re.match(r"\s*(NOT\s+)?NULL\b", text[i + 2:], re.IGNORECASE)
            if m:
                operand = "".join(out[atom:]).strip()
                out[atom:] = ["not_null" if m.group(1) else "is_null", "(", operand, ")"]
                i += 2 + m.end()
                continue
        if _is_word(ch) and not (out and _is_word(out[-1])):      # 一个词开始了
            j = i
            while j < n and _is_word(text[j]):
                j += 1
            word = text[i:j].lower()
            if word in ("true", "false"):                 # SQL / JSON 习惯的布尔写法
                out.append(word.capitalize())
                atom = len(out) - 1
                i = j
                continue
            atom = len(out)                             # 新的操作数从这里开始
        out.append(ch)
        i += 1
    return "".join(out)


def _fn_name(node: ast.Call) -> str:
    """调用的是什么函数（只认直接写名字的调用）。isnull / notnull 是 is null 的函数写法。"""
    return node.func.id.lower() if isinstance(node.func, ast.Name) else ""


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
            fn = _fn_name(node)
            if fn in _ROW_FNS:
                if node.keywords or len(node.args) != 1:
                    raise CheckError(f"主张 {claim!r} 里的 {fn}() 里只能放一列")
                continue
            if fn not in _AGG_FNS or node.keywords or len(node.args) != (0 if fn == "count_rows" else 1):
                raise CheckError(f"主张 {claim!r} 里的函数只能写 max(列) / min(列) / sum(列) / count(列) / distinct(列) / "
                                 "count_rows() / all(…) / any(…)，判空写 列 is null / 列 is not null")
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
    """这一行用到的值是空值：算不出真假——不判违规，报告里写明有几行没参与判断。"""


class _UnknownName(KeyError):
    """主张里用到的列不在结果里：判不了。"""


def _agg(node: ast.Call, rows: list):
    """多行结果上的汇总：max / min / sum / count / distinct 对一列（或逐行的表达式）算，count_rows 数行数，all / any 逐行判。

    空值一律不参与（和 SQL 一样）；一行都没参与就判不了。
    """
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
                continue                       # 这一行用到的值是空：不参与
        if fn == "all":
            return False if False in verdicts else (True if verdicts else None)
        return True if True in verdicts else (False if verdicts else None)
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
        if v is _Missing:
            raise _UnknownName(node.id)
        if v is None:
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
        fn = _fn_name(node)
        if fn in _ROW_FNS:                               # 判空：空值不是"算不动"，正是它要判的东西
            arg = node.args[0]
            try:                                    # 算式里有空值，算式本身就是空（和 SQL 一样）：这正是判空要判的东西
                v = env.get(arg.id.lower(), _Missing) if isinstance(arg, ast.Name) else _eval(arg, env, rows)
            except _Undecidable:
                v = None
            if v is _Missing:
                raise _UnknownName(getattr(arg, "id", "?"))
            return (v is None) if fn in ("is_null", "isnull") else (v is not None)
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

    某一行用到的值是空：这一行算不出真假，不判违规（想连空值一起判写 列 is null；没参与的行数由 explain_claim 说）；
    所有行都没参与 → None。
    判不了：没有主张、结果没有数据行、主张里的列不在结果里、数与字符串相比较之类算不动的。
    """
    node = compile_claim(claim)
    rows = (table or {}).get("rows") or []
    cols = [str(c).strip().lower() for c in (table or {}).get("columns") or []]
    if node is None or not rows:
        return None
    envs = [{c: _cell(v) for c, v in zip(cols, r)} for r in rows]
    judged = 0
    try:
        for env in envs:
            try:
                res = _eval(node, env, envs)
            except _Undecidable:
                continue
            if res is None:                      # all(…) 这类汇总里一行都没参与
                return None
            if res is not True:
                return False
            judged += 1
        return True if judged else None
    except (_UnknownName, TypeError, ZeroDivisionError, KeyError):
        return None


def _fmt_val(v) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _n2(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        if v.is_integer():
            return str(int(v))
        return f"{v:,.2f}".rstrip("0").rstrip(".") if abs(v) < 1e15 else f"{v:.3g}"
    return f"{v:,}" if isinstance(v, int) else str(v)


def _unparse(node) -> str:
    return ast.unparse(node) if hasattr(ast, "unparse") else "?"


def _counterexamples(node, false_envs: list, envs: list, cols: list) -> list:
    """不满足的依据：按行判的给不满足的行（最多 3 行）；带汇总函数的给各操作数的实际值。"""
    agg = any(isinstance(n, ast.Call) and _fn_name(n) in _AGG_FNS for n in ast.walk(node))
    lines = []
    if agg:
        env = false_envs[0]
        for cmp in (n for n in ast.walk(node) if isinstance(n, ast.Compare)):
            for operand in [cmp.left, *cmp.comparators]:
                if isinstance(operand, ast.Constant):
                    continue
                try:
                    v = _eval(operand, env, envs)
                except (_Undecidable, _UnknownName, TypeError, ZeroDivisionError):
                    continue
                text = f"{_unparse(operand)} 实际 {_fmt_val(v)}"
                if text not in lines:
                    lines.append(text)
            if len(lines) >= 6:
                break
        return lines[:6]
    for env in false_envs[:3]:
        lines.append(", ".join(f"{c}={_fmt_val(env[c])}" for c in cols if env.get(c) is not None) or "（这一行的值都是空）")
    if len(false_envs) > 3:
        lines.append(f"…共 {len(false_envs)} 行不满足")
    return lines


def explain_claim(claim: str, table: dict) -> dict:
    """一笔检查的结论说清楚：holds（成立 / 不成立 / 判不了）、note（一句话原因）、actual（数据实际是什么）、
    skipped（值为空、没参与判断的行数）。

    某一行用到的值是空：算不出真假，不判违规（和 SQL 的习惯一样），但这里会数清楚有几行没参与；
    所有行都没参与才算「判不了」。想连空值一起判，主张里写 列 is null / 列 is not null。
    """
    node = compile_claim(claim)
    rows = (table or {}).get("rows") or []
    cols = [str(c).strip().lower() for c in (table or {}).get("columns") or []]
    out = {"holds": None, "note": "", "actual": [], "skipped": 0, "claim_type": claim_type(claim)}
    if node is None:
        out["note"] = "只留证，不判"
        return out
    if not rows:
        out["note"] = "结果为空，判不了"
        return out
    envs = [{c: _cell(v) for c, v in zip(cols, r)} for r in rows]
    judged, skipped, false_envs = 0, 0, []
    try:
        for env in envs:
            try:
                res = _eval(node, env, envs)
            except _Undecidable:
                skipped += 1
                continue
            if res is None:
                out["note"] = "汇总里一行都没参与（用到的列全是空值），判不了"
                return out
            if res is not True:
                false_envs.append(env)
            else:
                judged += 1
    except _UnknownName as e:
        out["note"] = f"主张里的列 {e.args[0]!r} 不在结果里，判不了（结果的列：{', '.join(cols)}）"
        return out
    except TypeError:
        out["note"] = "数与字符串比较或相加，算不动，判不了（看 SQL 的别名和类型）"
        return out
    except (ZeroDivisionError, KeyError):
        out["note"] = "除数为 0 或列名对不上，判不了"
        return out
    out["skipped"] = skipped
    if false_envs:
        out["holds"] = False
        out["actual"] = _counterexamples(node, false_envs, envs, cols)
    elif not judged:
        out["note"] = f"{skipped} 行用到的值都是空，没参与判断，判不了——想判空值写 列 is null"
    else:
        out["holds"] = True
        if len(envs) == 1:
            out["actual"] = [", ".join(f"{c}={_fmt_val(envs[0][c])}" for c in cols)]
        else:
            out["actual"] = [f"参与判断 {judged} 行" + (f"，{skipped} 行的值为空没参与" if skipped else "")]
    return out


def claim_type(claim: str) -> str:
    """主张是哪一种：identity 恒等式断言（唯一、一致、重算——写成精确的等式 / 取值名单）/ threshold 实测 + 阈值（写成范围）/ ''（只留证）。"""
    node = compile_claim(claim)
    if node is None:
        return ""
    ops = [type(op) for n in ast.walk(node) if isinstance(n, ast.Compare) for op in n.ops]
    if any(op in (ast.Eq, ast.NotEq, ast.In, ast.NotIn) for op in ops) or not any(
            op in (ast.Lt, ast.LtE, ast.Gt, ast.GtE) for op in ops):
        return "identity"                           # 没有比较的（如 all(v is not null)）也算恒等式
    return "threshold"


CLAIM_TYPE_LABELS = {"identity": "恒等式", "threshold": "阈值", "": "只留证"}


def summarize_table(table: dict, limit: int = 12) -> list:
    """实测摘要（给试算用）：行数、每列的类型、去重数、空值数，数值列的范围与均值，取值少的列列出取值与占比。"""
    rows = (table or {}).get("rows") or []
    cols = [str(c).strip() for c in (table or {}).get("columns") or []]
    if not rows:
        return ["结果没有数据行（SQL 没查到东西）"]
    out = [f"行数 {len(rows)}"]
    for i, c in enumerate(cols[:limit]):
        vals = [_cell(r[i]) if i < len(r) else None for r in rows]
        nn = [v for v in vals if v is not None]
        nums = [v for v in nn if isinstance(v, (int, float)) and not isinstance(v, bool)]
        if len(nums) == len(nn) and nums:
            lo, hi = min(nums), max(nums)
            avg = sum(nums) / len(nums)
            text = f"最小 {_n2(lo)}｜最大 {_n2(hi)}｜均值 {_n2(round(avg, 4))}｜去重 {len(set(nums))}"
            if len(set(nums)) <= 8:
                text += "（" + "、".join(f"{_n2(v)}×{nums.count(v)}" for v in sorted(set(nums))) + "）"
        else:
            distinct = sorted(set(map(str, nn)))
            if len(distinct) <= 8 and nn:
                text = "、".join(f"{v} {sum(1 for x in nn if str(x) == v)}（{sum(1 for x in nn if str(x) == v) / len(vals):.0%}）" for v in distinct)
            else:
                text = f"去重 {len(distinct)}"
        if len(nn) < len(vals):
            text += f"｜空值 {len(vals) - len(nn)}（{(len(vals) - len(nn)) / len(vals):.0%}）"
        out.append(f"{c}：{text}")
    if len(cols) > limit:
        out.append(f"…另有 {len(cols) - limit} 列")
    return out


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


def _first_table(tables: list, empty_msg: str) -> dict:
    """结果里的第一张表；dbkit 报了错、或结果被截断的，不拿来当证据。"""
    if not tables:
        raise CheckError(empty_msg)
    table = tables[0]
    if table.get("error"):
        raise CheckError(f"dbkit 报错：{table['error']}")
    if table.get("truncated"):
        raise CheckError(f"结果被截断：count={table['truncated']}，只返回 {len(table['rows'])} 行——缩小范围（加 WHERE 或 LIMIT）重跑")
    return table


_SID_RE = re.compile(r"(S\d{3})", re.IGNORECASE)


def statement_fingerprint(sid: str, sql: str) -> str:
    """一条语句的身份：编号 + SQL。脚本重新生成后 SQL 变了，旧结果就对不上，会被要求重跑这一条。"""
    return hashlib.sha1(f"{sid}|{' '.join(str(sql or '').split())}".encode("utf-8")).hexdigest()[:12]


def make_statement_result(sid: str, tables: list, fingerprint: str = "", logged_at: str = "") -> dict:
    """一条画像语句执行后的结果 → 记录条目。只认第一张表；没有数据行也照样记（空表就是这条语句的结果）。"""
    t = _first_table(tables, f"语句 {sid} 的结果里没有解析到任何表（需要 dbkit 的 JSON，或表头一行 + 数据行）")
    return {"type": "statement", "sid": str(sid or "").upper(), "fingerprint": fingerprint or "",
            "columns": t["columns"], "rows": t["rows"],
            "note": f"结果里有 {len(tables)} 张表，只记第一张" if len(tables) > 1 else "",
            "logged_at": logged_at or _now()}


def match_result_files(files: list, script: dict) -> tuple:
    """结果文件 → ({编号: [文件…]}, [认不出编号的文件…])。按文件名里的语句编号（S001）认。"""
    known = {s["id"].upper() for s in (script or {}).get("statements") or []}
    out, unknown = {}, []
    for p in files:
        m = _SID_RE.search(Path(p).stem)
        sid = m.group(1).upper() if m else ""
        if sid in known:
            out.setdefault(sid, []).append(Path(p))
        else:
            unknown.append(Path(p))
    return out, unknown


# 【与资产级同源】到此为止
# ═══════════════════════════════════════════════════════════════

CLAIM_DOC = """# 怎么记一笔数据检查

查数据用库访问能力执行 SQL（内网是 dbkit），**结果选 JSON 输出、原样存盘**（dbkit 返回的 {ok, data, columns} 整个存下来；
也认表头一行 + 数据行的 CSV / 制表符 / 竖线 / Markdown 文本），然后记一笔：

    python {skill_dir}/run.py --object-dir {网目录} --stage log --purpose "这次检查想确认什么" --kind 引用完整性 --claim "orphan_cnt = 0" --sql "SELECT …" --result-file r.json

- **先试算再落账**：结果在本地，加 `--try` 工具当场算出成立不成立、数据实际是什么、实测摘要，不落账不占编号；看完去掉 `--try` 落账
- `--kind` 随手填一个词（引用完整性 / 基数 / 冗余一致性 / 唯一性 …），只用于展示；`--tables` 涉及哪些表（只用于展示）
- `--claim` 一句能判真假的主张；**两种记录，别混着写**：恒等式断言（唯一性、两列一致、按定义重算）写精确值 `orphan_cnt = 0`、
  `diff_cnt = 0`；实测 + 阈值（取值有哪些、几种组合、分布）写合理范围 `distinct(v) <= 10`、`max(n) / sum(n) < 0.9`，不猜精确值
- 主张里的列名就是 SQL 结果的别名。数字、字符串、比较、and/or/not、加减乘除、括号、in 都认；判空写 `v is null`
- 结果是多行不用改成一行：按列汇总再比写 `max(orphan_rate) < 0.01`、`sum(diff_cnt) = 0`、`count(v) = 4`；按行判写 `all(cnt > 0)`；
  某行的值为空算未知、不判违规，数清没参与的行数
- 不成立不是结论，是待办：恒等式不成立是真发现 → 改模型或写进 issues，在依据里引用它的编号；阈值不成立 → 改阈值重记（先 `--try`）或照原样落账并解释；
  SQL 写错了 → 改了重查，在依据里写「O003 当时写错，O004 重查成立」
- 写了 `data`（数据验证过）的信息，在它的 evidence 里引用检查编号（如 `O003`，成立或不成立都算）

指向检查（每个指向在主表里找得到吗）由 `--stage check` 按你写的指向起草：一个对象一条语句、每组指向一行，
执行、结果按编号存进 profile/results/，`--stage log-profile --result-file _internal/object/profile/results` 记下即可，不用自己写 SQL；
默认主张是全部匹配成立，想表达"基本能匹配、有少数例外"就在 log-profile 时带 `--claim "all(match_rate >= 0.99)"`。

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
    多行再汇总    SELECT o.cust_id, COUNT(*) AS n FROM … GROUP BY o.cust_id        -- 按列汇总：没有一个客户占过半
                  --claim "max(n) / sum(n) < 0.5"
    唯一性        SELECT (SELECT COUNT(*) FROM (SELECT DISTINCT cust_id, data_date FROM t)) AS key_cnt,
                        (SELECT COUNT(*) FROM t) AS row_cnt            -- 两个数分别从原表算，别在同一个子查询里数两遍
                  --claim "key_cnt = row_cnt"
"""

# ── 指向检查脚本（按模型里写的指向起草；只含事实，不含判断）──

DEFAULT_POINTER_CLAIM = "all(matched_cnt = notnull_cnt)"
ROW_NUMS = ("row_cnt", "notnull_cnt", "distinct_cnt", "matched_cnt", "match_rate")


def _obj(v) -> dict:
    return v if isinstance(v, dict) else {}


def _col(a: dict, name: str) -> str:
    """列名按说明书里的实际大小写落回去（模型写的是小写也行）；找不到就原样返回。"""
    low = str(name or "").strip().lower()
    return next((c["name"] for c in a["columns"] if c["name"].lower() == low), str(name or "").strip())


def _has_col(a: dict, name: str) -> bool:
    return any(c["name"].lower() == str(name or "").strip().lower() for c in a["columns"])


_DATE_RE = re.compile(r"'?\s*<\s*数据日期\s*>'?")                     # 必带条件里的占位符：<数据日期>、'<数据日期>'
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_NOTE_RE = re.compile(r"（[^（）]*）|\([^()]*\)|/\*.*?\*/")            # 条件里夹的说明：全角 / 半角括注、块注释


def _clean_condition(cond: str) -> str:
    """说明书里的必带条件原文 → 能直接拼进 WHERE 的片段：去掉行注释、括注里的说明文字、含中文的 AND 段（那些是写给人看的）。"""
    s = str(cond or "").split("--")[0]
    s = _NOTE_RE.sub(lambda m: m.group(0) if not _CJK_RE.search(m.group(0)) else "", s)
    parts = [x.strip() for x in re.split(r"\s+AND\s+", s, flags=re.IGNORECASE) if x.strip()]
    return " AND ".join(x for x in parts if not _CJK_RE.search(x.replace("<数据日期>", "")))


def _fill_date(cond: str, a: dict, date: str) -> str:
    """占位符 <数据日期> 换成能跑的值：给了 --date 就用它；没给就用这张表最新一个分区（分区列上的 MAX）。没有分区列可用就原样留着。"""
    if not _DATE_RE.search(cond):
        return cond
    if date:
        return _DATE_RE.sub("'" + str(date).strip().strip("'") + "'", cond)
    parts = [p for p in a.get("partition_columns") or [] if _has_col(a, p)]
    if not parts:
        return cond
    return _DATE_RE.sub("(SELECT MAX(" + _col(a, parts[0]) + ") FROM " + a["table"] + ")", cond)


def _where(a: dict, date: str = "") -> str:
    w = " AND ".join(_fill_date(_clean_condition(f["condition"]), a, date) for f in a["must_filters"] if f.get("condition"))
    return f" WHERE {w}" if w else ""


def _unfilled(a: dict, date: str) -> bool:
    """必带条件里的占位符没换掉（没有 --date、也没有分区列可用）——执行前要人手改。"""
    return any(_DATE_RE.search(_clean_condition(f["condition"])) and _DATE_RE.search(_fill_date(_clean_condition(f["condition"]), a, date))
               for f in a["must_filters"] if f.get("condition"))


_NUM_TYPE = re.compile(r"^(tiny|small|big)?int|^integer|^number|^numeric|^dec|^float|^double|^real|^serial|^money", re.IGNORECASE)
_STR_TYPE = re.compile(r"^(var)?char|^varchar2|^nvarchar|^text|^string|^clob", re.IGNORECASE)


def _type_of(a: dict, col: str) -> str:
    """列的类型大类（按说明书里记的类型）：num 数值 / str 字符串 / date 日期时间 / other（空或认不出）。"""
    tname = str(next((c.get("type") for c in a.get("columns") or [] if str(c.get("name") or "").lower() == str(col).lower()), "") or "")
    if _NUM_TYPE.search(tname):
        return "num"
    if _STR_TYPE.search(tname):
        return "str"
    return "date" if re.search(r"date|time", tname, re.IGNORECASE) else "other"


def _same_type(a: dict, c: str, b: dict, k: str) -> bool:
    ta, tb = _type_of(a, c), _type_of(b, k)
    return ta == tb and ta in ("num", "str")


def _as_text(col: str) -> str:
    return f"TRIM(CAST({col} AS VARCHAR))"            # 高斯 DWS：数值 / 日期 / 字符都能这样转成文本再比


def _sub(a: dict, cols: list, alias: str, distinct: bool = False, date: str = "") -> str:
    return (f"(SELECT {'DISTINCT ' if distinct else ''}{', '.join(cols)} FROM {a['table']}{_where(a, date)}) {alias}")


def _q(text: str) -> str:
    return str(text).replace("'", "''")


def pointer_statement(o: dict, pointers: list, assets: dict, date: str = "") -> dict:
    """一个有主表、有指向的对象 → 一条语句：每组指向一行（行数 / 非空值 / 去重 / 能在主表找到 / 匹配率）。

    关联按模型写的指向来：这张表的 column = 主表里的 to（没写 to 按对象块的 key.column）——不看库里的主键，绝大多数表没有。
    两边各自先过滤（必带条件写在各自的子查询里，列名不会撞；占位符 <数据日期> 已换成最新分区或 --date），再左连接，
    加上两边都有的分区列（快照表之间的关联要带上数据日期）。主表那一边按关联列去重：主表的键即使不唯一也不会把行数乘多。
    """
    home = assets[str(o.get("source") or "").strip()]
    shared = [p for p in home["partition_columns"] if p in {c["name"].lower() for c in home["columns"]}]
    parts, covered, casts = [], [], []
    for p in pointers:
        t = assets.get(str(p.get("asset") or "").strip())
        if not t or not t["table"]:
            continue
        c = _col(t, str(p.get("column") or ""))
        key = _col(home, str(p.get("to") or _obj(o.get("key")).get("column") or ""))
        if not key:
            continue
        h_sub = _sub(home, [key] + [_col(home, x) for x in shared], "h", distinct=True)
        both = [_col(t, x) for x in shared if _has_col(t, x)]
        lhs, rhs = (f"t.{c}", f"h.{key}") if _same_type(t, c, home, key) else (_as_text(f"t.{c}"), _as_text(f"h.{key}"))
        on = f"{lhs} = {rhs}" + "".join(f" AND t.{x} = h.{_col(home, s)}" for x, s in zip(both, [y for y in shared if _has_col(t, y)]))
        parts.append(
            f"SELECT '{_q(t['name'])}' AS src, '{_q(c)}' AS col, '{_q(key)}' AS to_col, COUNT(*) AS row_cnt, COUNT(t.{c}) AS notnull_cnt, "
            f"COUNT(DISTINCT t.{c}) AS distinct_cnt, COUNT(h.{key}) AS matched_cnt, "
            f"CASE WHEN COUNT(t.{c}) = 0 THEN 1 ELSE ROUND(COUNT(h.{key}) * 1.0 / COUNT(t.{c}), 4) END AS match_rate\n"
            f"FROM {_sub(t, [c] + both, 't', date=date)}\nLEFT JOIN {h_sub}\n  ON {on}")
        covered.append([t["name"], c, key])
        if not _same_type(t, c, home, key):
            casts.append(f"{t['name']}.{c}({_type_of(t, c)}) ↔ {home['name']}.{key}({_type_of(home, key)})：类型不同，两侧转成文本再比")
    if not parts:
        return {}
    return {"kind": "pointers", "key": o["name"], "object": o["name"], "asset": home["name"], "pointers": covered,
            "assets": [home["name"]] + [a for a, _c, _k in covered if a != home["name"]],
            "casts": casts,
            "where": {a["name"]: _where(a, date).strip() for a in [home] + [assets[x] for x, _c, _k in covered] if _where(a, date)},
            "purpose": f"指向「{o['name']}」的列都能在主表 {home['name']} 里找到吗（每组指向一行；按 列 = 主表的 to 列 关联）",
            "claim": DEFAULT_POINTER_CLAIM, "sql": "\nUNION ALL\n".join(parts)}


DEFAULT_WEAK_CLAIM = "all(both_cnt > 0)"


def weak_statement(o: dict, pointers: list, assets: dict, date: str = "") -> dict:
    """没有主表、有两组以上指向的对象 → 一条弱验证语句：指向两两对照，每对一行（各自的去重数、共同的取值数、各自的命中率）。

    没有主表就没法问"值在主表里有没有"，只能问"指着同一个对象的这些列，装的是不是同一批标识"：
    两列有共同的取值 → 互相印证（弱验证通过）；一个共同值都没有 → 对不上，要么不是同一个对象，要么各自装的是不同的东西。
    默认主张 all(both_cnt > 0)：每一对都有共同取值。命中率只作事实摆出来（两张表覆盖的范围不同，命中率低是正常的）。
    """
    ps = [p for p in pointers if assets.get(str(p.get("asset") or "").strip(), {}).get("table")]

    def dist(p: dict, as_text: bool) -> str:
        t = assets[str(p["asset"]).strip()]
        c = _col(t, str(p.get("column") or ""))
        w = _where(t, date)
        expr = _as_text(c) if as_text else c
        return f"(SELECT DISTINCT {expr} AS v FROM {t['table']}{w + ' AND' if w else ' WHERE'} {c} IS NOT NULL)"

    parts, covered, casts = [], [], []
    for i, a in enumerate(ps):
        for b in ps[i + 1:]:
            ta, tb = assets[str(a["asset"]).strip()], assets[str(b["asset"]).strip()]
            ca, cb = _col(ta, str(a.get("column") or "")), _col(tb, str(b.get("column") or ""))
            same = _same_type(ta, ca, tb, cb)
            if not same:
                casts.append(f"{ta['name']}.{ca}({_type_of(ta, ca)}) ↔ {tb['name']}.{cb}({_type_of(tb, cb)})：类型不同，两侧转成文本再比")
            sa, sb = dist(a, not same), dist(b, not same)
            parts.append(
                f"SELECT '{_q(ta['name'])}' AS src_a, '{_q(ca)}' AS col_a, '{_q(tb['name'])}' AS src_b, '{_q(cb)}' AS col_b, "
                f"(SELECT COUNT(*) FROM {sa}) AS distinct_a, (SELECT COUNT(*) FROM {sb}) AS distinct_b, "
                f"(SELECT COUNT(*) FROM {sa} WHERE v IN (SELECT v FROM {sb})) AS both_cnt")
            covered.append([ta["name"], ca, tb["name"], cb])
    if not parts:
        return {}
    names = sorted({x for c in covered for x in (c[0], c[2])})
    return {"kind": "weak", "key": o["name"], "object": o["name"], "asset": "", "pointers": covered, "assets": names, "casts": casts,
            "where": {assets[n]["name"]: _where(assets[n], date).strip() for n in names if _where(assets[n], date)},
            "purpose": f"指向「{o['name']}」的列两两对照：装的是同一批标识吗（每对一行）——没有主表，只能这样弱验证",
            "claim": DEFAULT_WEAK_CLAIM, "sql": "\nUNION ALL\n".join(parts)}


def build_profile_script(net: dict, facts: dict, prev: dict = None, date: str = "") -> dict:
    """指向检查脚本：每个有主表、有指向的对象一条语句（每组指向一行）；没有主表但有两组以上指向的对象一条弱验证语句（两两对照）。

    语句编号跟着对象走、只增不减：脚本重新生成后同一个对象沿用旧编号——SQL 没变的结果不用重跑；指向增减了 SQL 变、
    换新指纹，旧结果作废、重跑这一条。删掉的对象编号不给别的用。--date 记在脚本里：之后记结果时没带 --date 也按同一个日期起草，指纹才对得上。
    """
    assets = {a["name"]: a for a in facts["assets"]}
    date = str(date or "").strip() or str((prev or {}).get("date") or "").strip()
    stmts, skipped = [], []
    for o in net["objects"]:
        source = str(o.get("source") or "").strip()
        ps = [p for p in (net["by_object"].get(o["name"]) or []) if p["asset"] in assets and assets[p["asset"]]["table"]]
        if not source or source.lower() == "null":
            if len(ps) >= 2:
                s = weak_statement(o, ps, assets, date)
                if s:
                    stmts.append(s)
            elif ps:
                skipped.append(f"{o['name']}（没有主表，只有一组指向：指向检查、弱验证都做不了）")
            continue
        if source not in assets or not assets[source]["table"]:
            skipped.append(o["name"])
            continue
        if not ps:
            continue
        if len(ps) < len(net["by_object"].get(o["name"]) or []):
            skipped.append(f"{o['name']}（有指向的表没有目标表，那几组没起草）")
        s = pointer_statement(o, ps, assets, date)
        if s:
            stmts.append(s)
    prev_map = {(s.get("kind"), s.get("key") or ""): s["id"] for s in (prev or {}).get("statements") or [] if s.get("id")}
    taken = {i for i in prev_map.values()}
    for s in stmts:
        old = prev_map.get((s["kind"], s["key"]))
        if old:
            s["id"] = old
    counter = max([int(i[1:]) for i in taken if str(i)[1:].isdigit()] or [0])
    for s in stmts:
        if not s.get("id"):
            counter += 1
            s["id"] = f"S{counter:03d}"
    stmts.sort(key=lambda s: s["id"])
    for s in stmts:
        s["fingerprint"] = statement_fingerprint(s["id"], s["sql"])
    return {"schema_version": "2.0", "kind": "profile", "script_id": "object_pointers", "date": date,
            "generated_at": _now(), "statements": stmts, "skipped": sorted(set(skipped)),
            "unfilled": sorted({a["name"] for s in stmts for a in [assets[x] for x in s.get("assets") or []] if _unfilled(a, date)})}


def render_script_sql(script: dict) -> str:
    """给人看的清单：注释 + 全部语句。真正要执行的是 write_script_files 落下的每条一个文件（只认单条语句的工具用那个）。"""
    ensure_readonly(script)
    lines = ["-- 指向检查脚本：对象级数据验证",
             f"-- 生成时间：{script['generated_at']}",
             "-- 这只是清单；逐条执行的文件在同目录的 profile/ 下（每个文件一条语句，可直接交给 dbkit 这类只认单条语句的工具），",
             "-- 必带条件里的 <数据日期> 已经换好了（--date 指定的日期；没指定就是各表最新的一个分区），结果（dbkit 的 JSON 输出，原样存）",
             "-- 按编号存成 profile/results/编号.json，再 --stage log-profile --result-file profile/results 记下",
             (f"-- 数据日期：{script['date']}" if script.get("date") else "-- 数据日期：各表最新分区（要指定就 --stage check --date YYYY-MM-DD 重新起草）"),
             ""]
    for s in script["statements"]:
        lines.append(f"-- [{s['id']}] {s['purpose']}" + (f"  默认主张：{s['claim']}" if s.get("claim") else ""))
        for a, w in (s.get("where") or {}).items():
            lines.append(f"--   {a} 的必带条件：{w}")
        for c in s.get("casts") or []:
            lines.append(f"--   [类型] {c}")
        lines.append(s["sql"].rstrip() + ";")
        lines.append("")
    if script.get("skipped"):
        lines.append(f"-- 没法检查的对象：{'、'.join(script['skipped'])}")
    if script.get("unfilled"):
        lines.append(f"-- [注意] 这些表的必带条件里还有 <数据日期> 占位符（没有分区列可用）：{'、'.join(script['unfilled'])}——执行前手动替换，或 --date 指定")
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


def remove_stale_files(folder, script: dict) -> list:
    """profile/ 下语句文件按脚本重新落一遍；编号已经不在脚本里的旧文件删掉（结果目录不动，记过的结果还在日志里）。"""
    folder = Path(folder)
    keep = set()
    for p in write_script_files(script, folder):
        keep.add(p.name)
    gone = []
    for p in sorted(folder.glob("*.sql")):
        if p.name not in keep:
            p.unlink()
            gone.append(p.name)
    return gone


# ── 记录条目 ──

def make_check(purpose: str, sql: str, tables: list, kind: str = "", claim: str = "", assets=None,
               scope: str = "", logged_at: str = "") -> dict:
    """模型自己的一次检查 → 记录条目（未判）。缺目的 / SQL / 结果、主张写法认不出时抛 CheckError。"""
    purpose, sql, claim = str(purpose or "").strip(), str(sql or "").strip(), str(claim or "").strip()
    if not purpose:
        raise CheckError("要写目的（--purpose）：这次检查想确认什么")
    if not sql:
        raise CheckError("要带 SQL 原文（--sql 或 --sql-file）")
    if not tables:
        raise CheckError("结果为空：没有解析到任何表（需要 dbkit 的 JSON，或表头一行 + 数据行）")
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


def _float(v):
    n = _num(v)
    return n if n is not None else None


def fingerprint(entry: dict, prefix: str = "") -> str:
    """一笔检查的内容指纹：类型、目的、SQL、主张（空白归一）。同一笔检查不管记几次、排在第几位，指纹都一样。"""
    text = prefix + "|".join(" ".join(str(entry.get(k) or "").split())
                             for k in ("check_kind", "purpose", "sql", "claim"))                     # 记录条目上的字段名
    if not entry.get("check_kind") and entry.get("kind"):
        text = prefix + "|".join(" ".join(str(v or "").split()) for v in (entry.get("kind"), entry.get("purpose"), entry.get("sql"), entry.get("claim")))
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]          # 判过的检查上叫 kind，也算得出同一个指纹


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


def _check_note(e: dict, ex: dict) -> str:
    """记录上的备注：模型写的优先；否则判不了时说原因、成立时说有几行空值没参与。只留证的没有备注。"""
    if e.get("note"):
        return str(e["note"])
    if not e.get("claim"):
        return ""
    if ex["holds"] is None:
        return ex["note"]
    return f"{ex['skipped']} 行的值为空，没参与判断" if ex["skipped"] else ""


def _statement_rows(sid: str, s: dict, e: dict, claim: str) -> list:
    """一条语句的结果 → 每个指向一行（带这一行按主张算的结论）。列画像语句的行没有对象、不算结论。"""
    cols = [str(c).strip().lower() for c in e.get("columns") or []]
    rows = []
    for r in e.get("rows") or []:
        rec = dict(zip(cols, [_cell(v) for v in r]))
        if s["kind"] == "weak":                         # 弱验证：一对指向两行（各看自己那一侧的命中率），结论一样
            both, da, db = (_float(rec.get(k)) for k in ("both_cnt", "distinct_a", "distinct_b"))
            holds = evaluate_claim(claim, {"columns": e.get("columns") or [], "rows": [r]}) if claim else None
            for me, mine, other, d_me, d_other in ((0, "a", "b", da, db), (1, "b", "a", db, da)):
                rows.append({"sid": sid, "kind": "weak", "object": s.get("object", ""), "asset": str(rec.get(f"src_{mine}", "")),
                             "column": str(rec.get(f"col_{mine}", "")), "partner": f"{rec.get(f'src_{other}', '')}.{rec.get(f'col_{other}', '')}",
                             "to": "", "distinct_cnt": d_me, "both_cnt": both,
                             "a_in_b_rate": round(both / d_me, 4) if both is not None and d_me else None,
                             "b_in_a_rate": round(both / d_other, 4) if both is not None and d_other else None,
                             "holds": holds, "claim": claim})
            continue
        row = {"sid": sid, "kind": s.get("kind", ""), "object": s.get("object", "") if s["kind"] == "pointers" else "",
               "asset": str(rec.get("src", s.get("asset", ""))), "column": str(rec.get("col", "")), "to": str(rec.get("to_col", ""))}
        row.update({k: _float(rec.get(k)) for k in ("row_cnt", "notnull_cnt", "distinct_cnt")})
        if s["kind"] == "pointers":
            row.update({k: _float(rec.get(k)) for k in ("matched_cnt", "match_rate")})
            a, b = row.get("matched_cnt"), row.get("notnull_cnt")
            row["orphan_cnt"] = (int(b - a) if a is not None and b is not None else None)
            row["identity"] = (a == b) if a is not None and b is not None else None
            row["holds"] = evaluate_claim(claim, {"columns": e.get("columns") or [], "rows": [r]}) if claim else None
            row["claim"] = claim
        rows.append(row)
    return rows


def judge(entries: list, known: dict = None, script: dict = None) -> dict:
    """重算全部记录 → 证据。

    两种记录：statement（指向检查语句的结果，按编号）和 check（模型自己的检查）。指向检查的结论按脚本里的主张逐行算：
    每个指向一行，带 identity（全部匹配）/ holds（主张在这一行成立吗）；整条语句也记成一笔检查（kind 指向检查），
    编号按内容派生（见 _id_factory；编号表 ids 跟着证据文件保存）。坏记录隔离进 errors；脚本里已经没有的语句、
    或语句变了（SQL 指纹对不上）的结果进 stale，不影响其余。同一笔检查出现多次只留最近的一次、编号不变。
    """
    ids, checks, profile, errors, stale, by_fp = dict(known or {}), [], None, [], [], {}
    cid = _id_factory(ids, "O")
    latest, model_entries, stmt_checks = {}, [], {}
    for e in entries:
        if not isinstance(e, dict):
            errors.append({"id": "", "error": "记录不是 JSON 对象"})
            continue
        if e.get("type") == "statement":
            latest[str(e.get("sid") or "").upper()] = e
        elif e.get("type") == "check":
            model_entries.append(e)
        else:
            errors.append({"id": cid(e, "unknown") if e.get("type") == "check" else "", "error": f"认不出类型的记录 {e.get('type')!r}"})
    stmts = {str(s["id"]).upper(): s for s in (script or {}).get("statements") or []}
    rows, logged = [], []
    for sid in sorted(latest):
        e, s = latest[sid], stmts.get(sid)
        if s is None:
            stale.append(f"{sid}：脚本里已经没有这条语句（指向改了或对象删了），结果不再采用")
            continue
        if e.get("fingerprint") and s.get("fingerprint") and e["fingerprint"] != s["fingerprint"]:
            stale.append(f"{sid}：语句变了（{s.get('purpose', '')}），旧结果对不上——重跑这条再记")
            continue
        if e.get("logged_at"):
            logged.append(e["logged_at"])
        try:
            claim = str(e.get("claim") or s.get("claim") or "")        # 记结果时带的主张优先（想表达"基本匹配"就带阈值）
            rows += _statement_rows(sid, s, e, claim)
            if s["kind"] in ("pointers", "weak"):
                ex = explain_claim(claim, {"columns": e.get("columns") or [], "rows": e.get("rows") or []})
                check = {"kind": "指向检查" if s["kind"] == "pointers" else "弱验证", "assets": list(dict.fromkeys(s.get("assets") or [])),
                         "purpose": s.get("purpose", ""), "scope": "", "sql": s.get("sql", ""), "claim": claim,
                         "columns": list(e.get("columns") or []), "rows": list(e.get("rows") or []), "holds": ex["holds"],
                         "note": f"语句 {sid}" if ex["holds"] is not None else ex["note"], "actual": ex["actual"],
                         "claim_type": ex["claim_type"], "logged_at": e.get("logged_at", ""), "sid": sid}
                # 一条语句只留最近的一次结果；编号跟着语句走（算编号时不看主张：同一语句换个主张重记，编号不变）
                stmt_checks[sid] = {**check, "id": cid({**check, "claim": ""})}
        except CheckError as ex:
            errors.append({"id": sid, "error": str(ex)})
    for e in model_entries:
        try:
            ex = explain_claim(e.get("claim", ""), {"columns": e.get("columns") or [], "rows": e.get("rows") or []})
        except CheckError as cx:
            errors.append({"id": cid(e), "error": str(cx)})
            continue
        check_id = cid(e)
        by_fp[fingerprint(e)] = {"id": check_id, "kind": e.get("check_kind", ""), "assets": list(e.get("assets") or []),
                                 "purpose": e.get("purpose", ""), "scope": e.get("scope", ""), "sql": e.get("sql", ""),
                                 "claim": e.get("claim", ""), "columns": list(e.get("columns") or []),
                                 "rows": list(e.get("rows") or []), "holds": ex["holds"],
                                 "note": _check_note(e, ex),
                                 "actual": ex["actual"], "claim_type": ex["claim_type"], "logged_at": e.get("logged_at", "")}
    checks = [stmt_checks[sid] for sid in sorted(stmt_checks)] + list(by_fp.values())
    if rows:
        profile = {"rows": rows, "logged_at": max(logged) if logged else ""}
    return {"checks": checks, "profile": profile, "errors": errors, "stale": stale, "ids": ids}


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
    empty = {"checks": [], "profile": None, "errors": [], "stale": [], "ids": {}}
    if not p.exists():
        return empty
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return empty
    data = data if isinstance(data, dict) else {}
    for k, v in empty.items():
        data.setdefault(k, v)
    return data


def _n(v) -> str:
    return "未取到" if v is None else str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)


def _rate(v) -> str:
    return "—" if v is None else f"{float(v) * 100:.1f}%"


def row_verdict(r: dict) -> str:
    if r.get("kind") == "weak":
        return {True: "对得上", False: "对不上"}.get(r.get("holds"), "判不了" if r.get("claim") else "只留证")
    if r.get("identity") is True:
        return "全部匹配"
    if r.get("holds") is True:
        return "阈值内通过"
    if r.get("holds") is False:
        return "不成立"
    return "判不了" if r.get("claim") else "只留证"


def render_verification_report(evidence: dict, title: str = "") -> str:
    checks = (evidence or {}).get("checks") or []
    rows = [r for r in ((evidence or {}).get("profile") or {}).get("rows") or [] if r.get("kind") != "weak"]
    weak = [r for r in ((evidence or {}).get("profile") or {}).get("rows") or [] if r.get("kind") == "weak"]
    held = sum(1 for c in checks if c["holds"] is True)
    failed = sum(1 for c in checks if c["holds"] is False)
    L = [f"# 数据检查报告：{title}" if title else "# 数据检查报告", "",
         f"- 检查 {len(checks)} 笔" + (f"：成立 {held}｜不成立 {failed}｜其余只留证或判不了" if checks else "")]
    if rows:
        L += ["", "## 指向检查", "", "| 语句 | 对象 | 表 | 列 → 主表的列 | 行数 | 非空值 | 去重 | 能在主表找到 | 匹配率 | 结论 |", "|---|---|---|---|---|---|---|---|---|---|"]
        L += [f"| {r.get('sid', '')} | {r.get('object', '')} | {r.get('asset', '')} | {r.get('column', '')} → {r.get('to', '')} | "
              f"{_n(r.get('row_cnt'))} | {_n(r.get('notnull_cnt'))} | {_n(r.get('distinct_cnt'))} | {_n(r.get('matched_cnt'))} | "
              f"{_rate(r.get('match_rate'))} | {row_verdict(r) if r.get('object') else '只留证'} |" for r in rows]
    else:
        L += ["", "## 指向检查", "", "- 还没有记录"]
    L += ["", "## 弱验证（没有主表的对象：指向两两对照）", ""]
    if weak:
        L += ["| 语句 | 对象 | 列 | 对照的列 | 去重 | 共同取值 | 命中率 | 结论 |", "|---|---|---|---|---|---|---|---|"]
        L += [f"| {r.get('sid', '')} | {r.get('object', '')} | {r.get('asset', '')}.{r.get('column', '')} | {r.get('partner', '')} | "
              f"{_n(r.get('distinct_cnt'))} | {_n(r.get('both_cnt'))} | {_rate(r.get('a_in_b_rate'))} | {row_verdict(r)} |" for r in weak]
        L += ["", "没有主表就没法查「值在主表里有没有」，只能问「指着同一个对象的这些列，装的是不是同一批标识」："
              "有共同取值就互相印证（弱验证），一个共同值都没有就是对不上——确认是不是同一个对象，不是就分开建、或标 reliable: false 并写 issue。"
              "命中率低不一定是问题（两张表覆盖的范围可以不同）。"]
    else:
        L += ["- 还没有记录"]
    L += ["", "## 检查记录"]
    if checks:
        L += ["| 编号 | 类型 | 涉及的表 | 目的 | 主张 | 结论 |", "|---|---|---|---|---|---|"]
        cell = lambda x: str(x if x is not None else "").replace("|", "｜").replace("\n", " ")  # noqa: E731
        for c in checks:
            verdict = {True: "成立", False: "不成立", None: "只留证，不判" if not c["claim"] else "判不了"}[c["holds"]]
            actual = "；".join(c.get("actual") or [])
            shown = f"{verdict}（{actual or c.get('note') or ''}）" if (actual or c.get("note")) else verdict
            L.append(f"| {c['id']} | {cell(c['kind'])} | {cell('、'.join(c['assets']))} | {cell(c['purpose'])} | "
                     f"{CLAIM_TYPE_LABELS.get(c.get('claim_type') or claim_type(c['claim']), '') if c['claim'] else ''} `{cell(c['claim'])}` | {cell(shown)} |")
    else:
        L.append("- 还没有记录任何数据检查")
    failed_rows = [r for r in rows if r.get("object") and r.get("identity") is not True]
    if failed_rows:
        L += ["", "## 没全部匹配的指向", "",
              "每个指向的结论：全部匹配 / 阈值内 / 不成立。不成立的要有下文——这组键不能用于取数就在指向上标 `reliable: false` 并写 `issue`；"
              "指向错了就改；想表达「基本能匹配、有少数例外」就 log-profile 时带阈值主张（如 `all(match_rate >= 0.99)`）。", ""]
        L += [f"- {r['sid']} {r['object']} ← {r['asset']}.{r['column']}（→ 主表的 {r.get('to', '')}）：{row_verdict(r)}，非空 {_n(r.get('notnull_cnt'))}、"
              f"找到 {_n(r.get('matched_cnt'))}，匹配率 {_rate(r.get('match_rate'))}" for r in failed_rows]
    weak_bad = [r for r in weak if r.get("holds") is False]
    if weak_bad:
        L += ["", "## 弱验证对不上的指向", ""] + [f"- {r['sid']} {r['object']}：{r['asset']}.{r['column']} 和 {r['partner']} 没有共同取值"
                                                  f"（各自去重 {_n(r.get('distinct_cnt'))}）" for r in weak_bad]
    failed = [c for c in checks if c["holds"] is False]
    if failed:
        L += ["", "## 不成立的检查要有下文",
              "恒等式不成立（引用完整性、基数、重算）是真发现：改模型（基数、键是否可靠）或写进 issues，在依据里引用它的编号；"
              "阈值不成立是和预期差得远：改阈值重记（先 `--try` 试算），或照原样落账并在模型里解释。", ""]
        L += [f"- {c['id']}（{CLAIM_TYPE_LABELS.get(c.get('claim_type'), '')}）：`{c['claim']}`；数据实际：{'；'.join(c.get('actual') or [])}"
              for c in failed]
    stale = (evidence or {}).get("stale") or []
    if stale:
        L += ["", "## 对不上的结果", ""] + [f"- {s}" for s in stale]
    errors = (evidence or {}).get("errors") or []
    if errors:
        L += ["", "## 判不了的记录"]
        L += [f"- {e.get('id', '')}：{e.get('error', '')}" for e in errors]
    L.append("")
    return "\n".join(L)
