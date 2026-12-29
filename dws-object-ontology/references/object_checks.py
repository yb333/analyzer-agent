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


# 【与资产级同源】到此为止
# ═══════════════════════════════════════════════════════════════


CLAIM_DOC = """# 怎么记一笔数据检查

查数据用库访问能力执行 SQL（内网是 dbkit）。SQL 由你写、你执行；把结果原样存成文本文件
（表头一行 + 数据行；CSV、制表符、竖线、Markdown 表格都认；dbkit 输出末尾的 `_N rows in … ms_` 脚注、BOM、
表格边框会自动丢掉），然后记一笔：

    python {skill_dir}/run.py --object-dir {对象目录} --stage log --purpose "这次检查想确认什么" --kind 引用完整性 --claim "orphan_cnt = 0" --sql "SELECT …" --result-file r.txt

- `--kind` 随手填一个词（引用完整性 / 基数 / 冗余一致性 / 唯一性 …），只用于展示
- `--assets` 这次检查涉及哪些表（资产名，逗号分隔，可省）
- `--claim` 一句能判真假的主张：不写函数就是工具按结果逐行算、全部为真才算「成立」；不写就只留证、不判
- 主张里的列名就是 SQL 结果的别名。数字、字符串、比较、and/or/not、加减乘除、括号、in 都认
- 结果是多行也不用改成一行：按列汇总再比写 `max(orphan_rate) < 0.01`、`sum(diff_cnt) = 0`、`count(v) = 4`、
  `distinct(v) = 3`、`count_rows() = 0`；按行判写 `all(cnt > 0)`、`any(status = '失败')`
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
    多行再汇总    SELECT o.cust_id, COUNT(*) AS n FROM … GROUP BY o.cust_id        -- 按列汇总：没有一个客户占过半
                  --claim "max(n) / sum(n) < 0.5"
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
    """给人看的清单：注释 + 全部语句。真正要执行的是 write_script_files 落下的每条一个文件（只认单条语句的工具用那个）。"""
    ensure_readonly(script)
    lines = ["-- 关联列画像脚本：对象级数据验证的第一步",
             f"-- 生成时间：{script['generated_at']}",
             "-- 这只是清单；逐条执行的文件在同目录的 profile/ 下（每个文件一条语句，可直接交给 dbkit 这类只认单条语句的工具），",
             "-- 条件里的占位符（如 <数据日期>）换成实际值再执行；结果（dbkit 的 JSON 输出，原样存）按编号存成 profile/results/编号.json，",
             "-- 再 --stage log-profile --result-file profile/results 记下",
             ""]
    for s in script["statements"]:
        lines.append(f"-- [{s['id']}] {s['purpose']}")
        lines.append(s["sql"].rstrip() + ";")
        lines.append("")
    if script.get("skipped"):
        lines.append(f"-- 没有目标表、无法画像的表（说明书是旧版，没有加工事实）：{'、'.join(script['skipped'])}")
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



# ── 记录条目 ──

def make_profile(tables: list, script: dict = None, logged_at: str = "") -> dict:
    """画像结果（多条语句、每条一张表）→ 一条画像记录：每条语句一行，带上表与列。"""
    script = script or {}
    stmts = script.get("statements") or []
    tables = [t for t in tables if t.get("rows")]
    if stmts and len(tables) != len(stmts):
        raise CheckError(f"结果里有 {len(tables)} 张表，脚本是 {len(stmts)} 条语句，对不上号——逐个执行 profile/ 下的文件，"
                         "每条结果存一个文件到 profile/results/（按编号命名），再 --result-file profile/results")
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
def _check_note(e: dict, ex: dict) -> str:
    """记录上的备注：模型写的优先；否则判不了时说原因、成立时说有几行空值没参与。只留证的没有备注。"""
    if e.get("note"):
        return str(e["note"])
    if not e.get("claim"):
        return ""
    if ex["holds"] is None:
        return ex["note"]
    return f"{ex['skipped']} 行的值为空，没参与判断" if ex["skipped"] else ""


def judge(entries: list, known: dict = None) -> dict:
    """重算全部记录 → 证据。检查编号按内容派生（见 _id_factory；编号表 ids 跟着证据文件保存）；坏记录隔离进 errors，不影响其余。

    同一笔检查在记录里出现多次（比如重跑又记了一笔），只留最近的一次、编号不变。
    """
    ids, checks, profile, errors, by_fp = dict(known or {}), [], None, [], {}
    cid = _id_factory(ids, "O")
    for e in entries:
        if not isinstance(e, dict):
            errors.append({"id": cid({"purpose": str(e)[:80]}, "error") if isinstance(e, str) else "", "error": "记录不是 JSON 对象"})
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
                errors.append({"id": cid(e, "profile"), "error": str(ex)})
            continue
        if e.get("type") != "check":
            errors.append({"id": cid(e, "unknown"), "error": "认不出类型的记录"})
            continue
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
    checks = list(by_fp.values())
    return {"checks": checks, "profile": profile, "errors": errors, "ids": ids}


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
        cell = lambda x: str(x if x is not None else "").replace("|", "｜").replace("\n", " ")  # noqa: E731
        for c in checks:
            verdict = {True: "成立", False: "不成立",
                       None: "只留证，不判" if not c["claim"] else "判不了"}[c["holds"]]
            actual = "；".join(c.get("actual") or [])
            shown = f"{verdict}（{actual or c.get('note') or ''}）" if (actual or c.get("note")) else verdict
            L.append(f"| {c['id']} | {cell(c['kind'])} | {cell('、'.join(c['assets']))} | {cell(c['purpose'])} | "
                     f"{CLAIM_TYPE_LABELS.get(c.get('claim_type') or claim_type(c['claim']), '') if c['claim'] else ''} `{cell(c['claim'])}` | {cell(shown)} |")
    else:
        L.append("- 还没有记录任何数据检查")
    failed = [c for c in checks if c["holds"] is False]
    if failed:
        L += ["", "## 不成立的检查要有下文",
              "恒等式不成立（引用完整性、基数、重算）是真发现：改模型（基数、键是否可靠）或写进 issues，在依据里引用它的编号；"
              "阈值不成立是和预期差得远：改阈值重记（先 `--try` 试算），或照原样落账并在模型里解释。", ""]
        L += [f"- {c['id']}（{CLAIM_TYPE_LABELS.get(c.get('claim_type'), '')}）：`{c['claim']}`；数据实际：{'；'.join(c.get('actual') or [])}"
              for c in failed]
    errors = (evidence or {}).get("errors") or []
    if errors:
        L += ["", "## 判不了的记录"]
        L += [f"- {e.get('id', '')}：{e.get('error', '')}" for e in errors]
    L.append("")
    return "\n".join(L)
