"""ontology_checks —— 查数据：画像、记检查、算主张、留证（本体技能里「查」的这一侧）。

分工（用户定调）：标准的动作固化在工具里，判断归模型。所以：
    工具起草画像 SQL（只含事实）：第一轮 行数 + 各列非空数/去重数/最小最大或长度；记下后按列的角色 × 形态出第二轮
        （频次表、码表、函数依赖与条件非空、分位、互斥、时间、键分析）；说明书有了再按声明起草标准检查
    模型自己决定查什么、自己写 SQL、用库访问能力（内网是 dbkit）执行，然后记一笔：目的、SQL、原始结果、一句主张
    工具不看 SQL 怎么写、不约定别名，只做确定性的事：按结果把主张算成 成立 / 不成立 / 判不了（并把数据实际是什么摆出来），
        把画像结果按语句编号记下并逐列落事实

画像语句一条一个编号（S001…）、一个文件；结果按编号存成 profile/results/S001.json，--stage log-profile 按编号认。
主张是一句对结果列的判断，工具逐行算，全部为真才算成立：
    key_cnt = row_cnt          diff_cnt = 0           null_cnt = 0           v is null or v in ('个人', '企业')
    列名就是 SQL 里的结果别名；数字、字符串、比较、and/or/not、加减乘除、括号、in、is null 都认。
    某一行的值是空：这一行算不出真假，不判违规（数清楚有几行没参与）；结果为空、列名对不上 → 判不了（如实记下，不猜）。

本技能不连库。本模块只依赖标准库，只读 /analyze 留下的知识草稿（从不改写它）。

对外：
    build_profile_script(dossier, dialect, scope, manual)   画像脚本（第一轮 + 已有事实撑得起的后续轮次 + 标准检查）
    render_script_sql(script) / write_script_files(script, folder) / ensure_readonly(script)
    parse_result_text(text)                         结果文本 → [{columns, rows}]（引号里的多行文本不会被劈开）
    evaluate_claim(claim, table) / explain_claim(claim, table)   主张 → True / False / None；说清结论、原因、数据实际是什么
    make_check(dossier, purpose, sql, tables, …)    模型自己的一次检查 → 记录条目
    make_statement_result(sid, tables, fp) / match_result_files(files, script)   画像语句的结果 → 记录条目
    read_log / append_log                           data_log.jsonl
    judge(dossier, entries)                         整体重算 → dossier["data_evidence"]
    check_map / holds_on / cited_ids / actual_values / grain_status
    field_shape / field_flags / render_verification_report

Author: 院博
"""

from __future__ import annotations

import ast
import hashlib
import json
import operator
import re
from datetime import datetime
from pathlib import Path

from ontology_view import _WINDOW_TOKENS, name_stem, same_stem_clusters   # 同干的簇：码值↔名称的候选从这里来

PROFILE_CHUNK = 20   # 列画像每条语句聚合多少列（132 列 → 7 条）

_FIELD_METRIC_RE = re.compile(r"^(F\d{3})_(notnull|distinct|min|max|len_min|len_avg|len_max|blank|zero|neg|avg)$", re.IGNORECASE)
_CITATION_RE = re.compile(r"\bC(\d{3})\b")

CLAIM_DOC = """# 怎么记一笔数据检查

查数据用库访问能力执行 SQL（内网是 dbkit）。SQL 由你写、你执行；**结果选 JSON 输出，原样存成文件**（dbkit 返回的
{ok, data, columns, count} 整个存下来，一个文件一条语句的结果），然后记一笔：

    python {skill_dir}/run.py --asset-dir {资产目录} --stage log --purpose "这次检查想确认什么" --kind 唯一性 --fields F001,F128 --claim "key_cnt = row_cnt" --sql "SELECT …" --result-file r.json

**先试算，再落账**（结果已经在本地，不用再扫库）：加 `--try` 只算不记，工具当场告诉你 成立 / 不成立 / 判不了、数据实际是什么、
每列的实测摘要；看完再决定怎么写。不成立时：恒等式 → 落账并写进矛盾；探索性的猜测 → 改成阈值写法或去掉主张，再落账。

两种记录，别混着写：
    恒等式断言   验证一个恒等式——唯一性、两列一致、按定义重算：写成精确的等式或取值名单
                key_cnt = row_cnt      diff_cnt = 0      a_name = b_name      v in ('个人', '企业')
    实测 + 阈值  探索事实——取值有哪些、几种组合、分布：写合理范围，不猜精确值
                distinct(v) <= 10      max(share) < 0.9      null_rate < 0.05      all(n > 0)

- `--kind` 随手填一个词（唯一性 / 一致性 / 重算 / 取值 / 分布…），只用于展示
- `--fields` 这次检查涉及哪些列（编号或列名，可省）
- `--claim` 一句能判真假的主张：不写函数就是工具按结果逐行算、全部为真才算「成立」；不写就只留证、不判
- 主张里的列名就是 SQL 结果的别名。数字、字符串、比较、and/or/not、加减乘除、括号、in、is null / is not null 都认
- 结果是多行也不用改成一行：按列汇总再比写 `max(n) < 100`、`sum(diff_cnt) = 0`、`count(v) = 4`、`distinct(v) = 3`、
  `count_rows() = 0`；按行判写 `all(cnt > 0)`、`any(status = '失败')`
- 某一行的值是空：这一行算不出真假，不判违规，工具会数清有几行没参与（想连空值一起判就写 `v is null or …`）
- 让 SQL 返回一行数字，主张对着数字写，最不容易判不了。结果为空、列名对不上、dbkit 报错、结果被截断（count 比返回的行数多）
  都会记「判不了」并说清原因——截断的缩小范围重跑
- **不成立不是结论，是待办**：工具会把数据实际是什么摆出来。恒等式不成立 → 改说明书或写进 conflicts，并在依据里引用这笔的编号；
  SQL 写错了 → 改了重查，重查后在依据里写「C003 当时写错，C004 重查成立」。没有下文的不成立检查，`--stage check` 报缺口

常见写法：
    唯一性        SELECT (SELECT COUNT(*) FROM (SELECT DISTINCT cust_id, data_date FROM t)) AS key_cnt,
                        (SELECT COUNT(*) FROM t) AS row_cnt            -- 两个数分别从原表算，别在同一个子查询里数两遍
                  --claim "key_cnt = row_cnt"                        -- 恒等式
    一致性        SELECT SUM(CASE WHEN a.x <> b.y THEN 1 ELSE 0 END) AS diff_cnt FROM t a JOIN u b ON a.k = b.k
                  --claim "diff_cnt = 0"                             -- 恒等式
    非空          SELECT SUM(CASE WHEN col IS NULL THEN 1 ELSE 0 END) AS null_cnt FROM t
                  --claim "null_cnt = 0"                             -- 恒等式
    判空          SELECT col AS v, COUNT(*) AS n FROM t GROUP BY col        -- 分组结果里有一组是空值：明写它该不该在
                  --claim "v is null or v in ('个人', '企业')"
    取值          SELECT col AS v, COUNT(*) AS n FROM t GROUP BY col        -- 探索：写阈值，不猜名单
                  --claim "distinct(v) <= 10 and max(n) / sum(n) < 0.9"
    分布          SELECT stage_code, COUNT(*) AS n FROM t GROUP BY stage_code
                  --claim "max(n) / sum(n) < 0.6"                      -- 阈值：最大的一组不超过 60%
    按定义重算    SELECT SUM(CASE WHEN ABS(a - (b + c)) > 0.01 THEN 1 ELSE 0 END) AS diff_cnt FROM t
                  --claim "diff_cnt = 0"                             -- 恒等式
"""

class CheckError(ValueError):
    """检查记录不合形（缺目的/SQL/结果、字段不存在、主张写法认不出）。调用方打印后 exit 2。"""


# ═══════════════════════════════════════════════════════════════
# 基础画像 SQL（只含事实）
# ═══════════════════════════════════════════════════════════════

def _col_metrics(f: dict) -> list:
    """一列在第一轮画像里取哪些指标 (别名, SQL)：非空数、去重数；数值/日期取最小最大；数值再取零值与负数的行数；
    字符串看长度（最短 / 平均 / 最长）和空白串——字母序的最大值没意义，带回的多行文本还会把结果撑坏。"""
    col, fid, tk = f["name"], f["id"], f.get("type_kind") or ""
    out = [("notnull", f"COUNT({col})"), ("distinct", f"COUNT(DISTINCT {col})")]
    if tk in ("number", "date", "datetime", "char1", "boolean"):
        out += [("min", f"MIN({col})"), ("max", f"MAX({col})")]
    if tk == "number":
        out += [("zero", f"SUM(CASE WHEN {col} = 0 THEN 1 ELSE 0 END)"),
                ("neg", f"SUM(CASE WHEN {col} < 0 THEN 1 ELSE 0 END)"), ("avg", f"AVG({col})")]
    if tk == "string":
        out += [("len_min", f"MIN(LENGTH({col}))"), ("len_avg", f"ROUND(AVG(LENGTH({col})), 1)"),
                ("len_max", f"MAX(LENGTH({col}))"),
                ("blank", f"SUM(CASE WHEN {col} IS NOT NULL AND TRIM({col}) = '' THEN 1 ELSE 0 END)")]
    return [(f"{fid}_{m}", expr) for m, expr in out]


def _where(scope: str) -> str:
    return f"\nWHERE {scope}" if scope else ""


def round1_statements(dossier: dict, target: str, scope: str, dialect: str = "") -> list:
    """全景第一步（prepare 时一次出全，只依赖 DDL 和草稿）：行数 + 每 20 列一条的宽表（一行结果）+ 候选粒度键分析。
    记下后工具据此给每列定形态、按规则自动追加第二步（取值、函数依赖、互斥、码值↔名称）。"""
    stmts = [{"round": 1, "kind": "rows", "purpose": "范围内的总行数", "metrics": ["row_cnt"],
              "sql": f"SELECT COUNT(*) AS row_cnt\nFROM {target}{_where(scope)}"}]
    for i in range(0, len(dossier["fields"]), PROFILE_CHUNK):
        chunk = dossier["fields"][i:i + PROFILE_CHUNK]
        parts, metrics = [], []
        for f in chunk:
            for alias, expr in _col_metrics(f):
                parts.append(f"{expr} AS {alias}")
                metrics.append(alias)
        stmts.append({
            "round": 1, "kind": "columns", "purpose": f"第一轮·列画像：{chunk[0]['name']} … {chunk[-1]['name']}",
            "field_ids": [f["id"] for f in chunk], "metrics": metrics,
            "sql": "SELECT\n  " + ",\n  ".join(parts) + f"\nFROM {target}{_where(scope)}",
        })
    for s in _key_statements(dossier, target, scope):        # 候选粒度键来自 DDL / 加工逻辑（看数据之前就知道候选是谁）
        s["round"] = 1
        stmts.append(s)
    return stmts


def _shapes(dossier: dict) -> dict:
    """每列的数据形态（第一轮记下后才有）。"""
    return {fid: (fe or {}).get("shape") or "" for fid, fe in ((dossier.get("data_evidence") or {}).get("fields") or {}).items()}


def _null_rate(dossier: dict, fid: str):
    return _num(((dossier.get("data_evidence") or {}).get("fields") or {}).get(fid, {}).get("null_rate"))


def _distinct(dossier: dict, fid: str):
    return _num(((dossier.get("data_evidence") or {}).get("fields") or {}).get(fid, {}).get("distinct"))


def _cast(col: str, dialect: str) -> str:
    """一列的值转成文本（多列并进同一个结果列时类型要一致）。"""
    return f"TO_CHAR({col})" if dialect == "oracle" else f"CAST({col} AS VARCHAR)"


def _limit(dialect: str, n: int) -> str:
    """只取前 n 行。"""
    return f"LIMIT {n}" if dialect != "oracle" else f"FETCH FIRST {n} ROWS ONLY"


def _chunks(items: list, size: int) -> list:
    return [items[i:i + size] for i in range(0, len(items), size)]


def _pack(items: list, weight, budget: int) -> list:
    """按"行数预算"打包：每个条目有预计行数，累加不超过预算的装进同一条语句（结果要小）。"""
    out, cur, used = [], [], 0
    for it in items:
        w = max(1, weight(it))
        if cur and used + w > budget:
            out.append(cur)
            cur, used = [], 0
        cur.append(it)
        used += w
    if cur:
        out.append(cur)
    return out


FREQ_ROWS = 60           # 频次表：一条语句最多带多少行
FREQ_TOP = 30            # 去重数多的列只列前 30 个值（去重数第一轮已知，报告里写"另有 N 个"）
FD_B_CHUNK = 40          # 函数依赖：一条语句看多少个被依赖列
FD_MAX_DETERMINANTS = 12
MUTEX_CHUNK = 50         # 互斥 / 同进同出：几对并成一条
MUTEX_MAX_PAIRS = 400
PARTIAL_NULL = (0.01, 0.99)   # 空值率在这个区间里算"时有时无"
CODE_TOKENS = {"id", "no", "code", "cd", "key", "type", "typ", "lvl", "level", "status", "stat", "cls", "class"}
NAME_TOKENS = {"name", "nm", "shrtname", "desc"}
ASK_ROWS = 60            # 按需出题：一条语句最多带多少行


def _enum_fields(dossier: dict, shapes: dict, roles=None, max_distinct: int = None) -> list:
    out = []
    for f in dossier["fields"]:
        if shapes.get(f["id"]) != "enum" or f.get("role") == "audit":
            continue
        if roles and f.get("role") not in roles:
            continue
        d = _distinct(dossier, f["id"])
        if max_distinct is not None and (d is None or d > max_distinct):
            continue
        out.append(f)
    return out


def _partial_null_fields(dossier: dict) -> list:
    out = []
    for f in dossier["fields"]:
        r = _null_rate(dossier, f["id"])
        if r is not None and PARTIAL_NULL[0] <= r <= PARTIAL_NULL[1] and f.get("role") != "audit":
            out.append(f)
    return out


def _code_name_pairs(dossier: dict, shapes: dict) -> list:
    """名字同干的两个枚举列，一个是码值（id/code/type/lvl…）、一个是名称（name/desc）：码值↔名称的对应表。"""
    enum = {f["id"] for f in _enum_fields(dossier, shapes)}
    out = []
    for c in same_stem_clusters(dossier["fields"]):
        members = [f for f in c if f["id"] in enum]
        for a in members:
            ta = [t for t in a["name"].lower().split("_") if t and t not in _WINDOW_TOKENS]
            for b in members:
                tb = [t for t in b["name"].lower().split("_") if t and t not in _WINDOW_TOKENS]
                if a is not b and ta and tb and ta[-1] in CODE_TOKENS and tb[-1] in NAME_TOKENS and tb[:-1] in (ta, ta[:-1]):
                    out.append((a, b))                 # cust_type → cust_type_name、region_id → region_name；cust_lvl → cust_type_name 不算
    return out


# ── 第一梯队 ──

def _freq_statements(dossier: dict, target: str, scope: str, shapes: dict, dialect: str) -> list:
    """枚举列的频次表与占比。按行数预算打包：标志列（两三个值）十来个并一条，取值多的两三个并一条。"""
    cols = _enum_fields(dossier, shapes)
    out = []
    for k, chunk in enumerate(_pack(cols, lambda f: min(_distinct(dossier, f["id"]) or 1, FREQ_TOP) + 1, FREQ_ROWS)):
        parts = []
        for f in chunk:
            v = _cast(f["name"], dialect)
            d = _distinct(dossier, f["id"]) or 0
            tail = f"\nORDER BY n DESC {_limit(dialect, FREQ_TOP)}" if d > FREQ_TOP else ""
            parts.append(f"SELECT '{f['name']}' AS col, {v} AS v, COUNT(*) AS n\nFROM {target}{_where(scope)} GROUP BY {v}" + tail)
        sql = "\nUNION ALL\n".join(parts)
        if any("ORDER BY" in p for p in parts):
            sql = "\nUNION ALL\n".join(f"SELECT * FROM ({p}) u{i}" for i, p in enumerate(parts))
        out.append({"round": 2, "kind": "freq", "key": f"freq_{k}", "field_ids": [f["id"] for f in chunk],
                    "purpose": f"取值频次：{', '.join(f['name'] for f in chunk[:5])}{'…' if len(chunk) > 5 else ''}（每个值多少行）",
                    "sql": sql})
    return out


def _fd_statements(dossier: dict, target: str, scope: str, shapes: dict, dialect: str) -> list:
    """哪些列解释哪些列：函数依赖。决定因素只取 维度 / 关系 里的枚举列（码值、分类、机构——机构→区域这种层级就从这来）
    和粒度键的各列（粒度键的一列解释了哪些属性 = 那些属性挂在哪一级）；标志列不当决定因素。结果一行。"""
    by = {f["id"]: f for f in dossier["fields"]}
    dets = [(a, "enum") for a in _enum_fields(dossier, shapes, roles=("dimension", "relation"), max_distinct=50)
            if (_null_rate(dossier, a["id"]) or 0) <= 0.5]
    dets.sort(key=lambda x: ({"dimension": 0, "relation": 1}.get(x[0].get("role"), 9), x[0]["id"]))
    cands = dossier.get("skeleton", {}).get("identity_candidates") or []
    for fid in (cands[0]["ids"] if cands else [])[:3]:
        if fid in by and by[fid].get("type_kind") not in ("date", "datetime"):
            dets.append((by[fid], "grain"))
    dets = dets[:FD_MAX_DETERMINANTS + 3]
    out = []
    for a, kind in dets:
        if kind == "enum":
            b_ids = [f["id"] for f in _enum_fields(dossier, shapes) if f["id"] != a["id"]]
        else:
            b_ids = [f["id"] for f in dossier["fields"] if f["id"] != a["id"] and f.get("role") in ("attribute", "dimension", "relation")]
        for k, chunk in enumerate(_chunks(b_ids, FD_B_CHUNK)):
            inner, outer = ["COUNT(*) AS n"], []
            for fid in chunk:
                col = by[fid]["name"]
                inner += [f"COUNT(DISTINCT {col}) AS {col}__d"]
                outer += [f"MAX({col}__d) AS {col}__fd", f"SUM(CASE WHEN {col}__d > 1 THEN 1 ELSE 0 END) AS {col}__bad"]
            sql = (f"SELECT COUNT(*) AS grp_cnt, {', '.join(outer)}\nFROM (SELECT {_cast(a['name'], dialect)} AS v, "
                   f"{', '.join(inner)}\nFROM {target}{_where(scope)} GROUP BY {_cast(a['name'], dialect)}) x")
            out.append({"round": 2, "kind": "fd", "key": a["id"] if len(_chunks(b_ids, FD_B_CHUNK)) == 1 else f"{a['id']}#{k}",
                        "field_id": a["id"], "b_ids": list(chunk),
                        "purpose": f"函数依赖：{a['name']} 解释了哪些列（每个取值下各列有几个不同值）", "sql": sql})
    return out


def _mutex_statements(dossier: dict, target: str, scope: str) -> list:
    """哪些列绑死：时有时无的列两两——从不同时有值（互斥）、要空一起空（同进同出）。"""
    cols = _partial_null_fields(dossier)
    pairs = [(a["id"], b["id"]) for i, a in enumerate(cols) for b in cols[i + 1:]]
    if len(pairs) > MUTEX_MAX_PAIRS:                      # 太多就只看名字有共同词的
        by = {f["id"]: f for f in dossier["fields"]}

        def related(p):
            ta = set(by[p[0]]["name"].lower().split("_")) - {"is", "has"}
            tb = set(by[p[1]]["name"].lower().split("_")) - {"is", "has"}
            return bool(ta & tb)
        pairs = [p for p in pairs if related(p)]
    out = []
    by = {f["id"]: f for f in dossier["fields"]}
    for k, chunk in enumerate(_chunks(pairs, MUTEX_CHUNK)):
        parts = []
        for i, (fa, fb) in enumerate(chunk):
            a, b = by[fa]["name"], by[fb]["name"]
            parts.append(f"SUM(CASE WHEN {a} IS NOT NULL AND {b} IS NOT NULL THEN 1 ELSE 0 END) AS p{i:03d}_both, "
                         f"SUM(CASE WHEN {a} IS NULL AND {b} IS NULL THEN 1 ELSE 0 END) AS p{i:03d}_null")
        out.append({"round": 2, "kind": "mutex", "key": f"mutex_{k}", "pairs": [list(p) for p in chunk],
                    "purpose": "互斥与同进同出：" + "；".join(f"{by[a]['name']}×{by[b]['name']}" for a, b in chunk[:6])
                               + ("…" if len(chunk) > 6 else ""), "sql": f"SELECT {', '.join(parts)}\nFROM {target}{_where(scope)}"})
    return out


def _key_statements(dossier: dict, target: str, scope: str) -> list:
    """候选粒度键：范围内唯一吗；每个分区里唯一吗；多列的键去掉任一列还唯一吗（多余的键）。
    不唯一时加哪一列就唯一，等结果出来再追（followup_statements）。"""
    cands = dossier.get("skeleton", {}).get("identity_candidates") or []
    if not cands:
        return []
    top = cands[0]["ids"]
    by = {f["id"]: f for f in dossier["fields"]}
    key_cols = [by[i]["name"] for i in top if i in by]
    where = _where(scope)

    def distinct_count(cols) -> str:
        return f"(SELECT COUNT(*) FROM (SELECT DISTINCT {', '.join(cols)} FROM {target}{where}))"

    out = [{"round": 2, "kind": "key", "key": "unique", "field_ids": list(top),
            "purpose": f"粒度键分析：候选粒度键（{', '.join(key_cols)}）在范围内唯一吗",
            "sql": f"SELECT COUNT(*) AS key_cnt FROM (SELECT DISTINCT {', '.join(key_cols)} FROM {target}{where}) x"}]
    if len(top) > 1:
        parts = [f"{distinct_count([by[i]['name'] for i in top if i != drop and i in by])} AS drop_{by[drop]['name']}" for drop in top]
        out.append({"round": 2, "kind": "key", "key": "drop", "field_ids": list(top),
                    "purpose": "粒度键分析：去掉粒度键里的任一列，还唯一吗（还唯一说明那一列是多余的）",
                    "sql": f"SELECT {', '.join(parts)}"})
    part_col = next((c for c in dossier["asset"].get("partition", {}).get("columns") or []
                     if c in {f["name"] for f in dossier["fields"]}), "")
    if part_col:
        others = [c for c in key_cols if c != part_col]
        sql = (f"SELECT 'rows' AS kind, {_cast(part_col, 'dws')} AS part, COUNT(*) AS n FROM {target}{where} GROUP BY {_cast(part_col, 'dws')}\n"
               f"UNION ALL\nSELECT 'keys', part, COUNT(*) FROM (SELECT DISTINCT {_cast(part_col, 'dws')} AS part, {', '.join(others)} "
               f"FROM {target}{where}) x GROUP BY part")
        out.append({"round": 2, "kind": "key", "key": "part", "field_ids": list(top),
                    "purpose": f"粒度键分析：每个 {part_col} 分区里候选粒度键唯一吗", "sql": sql})
    return out


def round2_statements(dossier: dict, target: str, scope: str, dialect: str = "") -> list:
    """全景第二步（第一步记下后工具按形态规则自动追加，不用模型判断）：每列的取值、哪些列解释哪些列、哪些列绑死、码值↔名称。
    要等第一步记下（有了形态）才出得来。每条语句的结果都很小。"""
    de = dossier.get("data_evidence") or {}
    if not de.get("rows") or not de.get("fields"):         # 列指标（形态）记下了才出第二步：按形态规则追加，不看模型判断
        return []
    shapes = _shapes(dossier)
    out = _freq_statements(dossier, target, scope, shapes, dialect)
    out += _fd_statements(dossier, target, scope, shapes, dialect)
    out += _mutex_statements(dossier, target, scope)
    by = {f["id"]: f for f in dossier["fields"]}
    for k, chunk in enumerate(_chunks(_code_name_pairs(dossier, shapes), 4)):
        parts = [f"SELECT '{a['name']}>{b['name']}' AS pair, {_cast(a['name'], dialect)} AS code, {_cast(b['name'], dialect)} AS lbl, "
                 f"COUNT(*) AS n\nFROM {target}{_where(scope)} GROUP BY {_cast(a['name'], dialect)}, {_cast(b['name'], dialect)}"
                 for a, b in chunk]
        out.append({"round": 2, "kind": "map", "key": f"map_{k}", "field_ids": sorted({x["id"] for p in chunk for x in p}),
                    "purpose": "码值与名称的对应：" + "、".join(f"{a['name']}→{b['name']}" for a, b in chunk),
                    "sql": "\nUNION ALL\n".join(parts)})
    return out


def followup_statements(dossier: dict, target: str, scope: str) -> list:
    """看结果才出得了的追查：候选粒度键不唯一 → 加哪一列就唯一（缺的键）。"""
    facts = ((dossier.get("data_evidence") or {}).get("facts") or {})
    k = facts.get("key") or {}
    if k.get("unique") is not False or k.get("add") is not None or not k.get("fields"):
        return []
    by = {f["id"]: f for f in dossier["fields"]}
    key_cols = [by[i]["name"] for i in k["fields"] if i in by]
    where = _where(scope)
    shapes = _shapes(dossier)
    adds = [f for f in dossier["fields"] if f["id"] not in k["fields"] and shapes.get(f["id"]) in ("id", "enum")]
    out = []
    for i, chunk in enumerate(_chunks(adds, 20)):
        parts = [f"(SELECT COUNT(*) FROM (SELECT DISTINCT {', '.join(key_cols + [f['name']])} FROM {target}{where})) AS add_{f['name']}"
                 for f in chunk]
        out.append({"round": 3, "kind": "key", "key": f"add_{i}", "field_ids": [f["id"] for f in chunk],
                    "purpose": "粒度键分析：候选粒度键加上哪一列就能唯一（缺的键）：" + ", ".join(f["name"] for f in chunk[:6])
                               + ("…" if len(chunk) > 6 else ""), "sql": f"SELECT {', '.join(parts)}"})
    return out


# ── 第二档：按问题出题（--stage ask）──

ASK_KINDS = {
    "null_of": ("条件非空", "这一列的空值是不是跟着某个列走"),
    "dist_of": ("分位", "度量列的分布（分位数）"),
    "implies": ("标签蕴含", "这个标签和别的标签之间：谁推出谁、谁和谁互斥"),
    "pair": ("两列对应", "两列的对应表（是不是一对一）"),
}


def normalize_ask(dossier: dict, kind: str, fields: list) -> dict:
    """--stage ask 的参数 → 一条出题请求（校验列存在、形态合适）。不合适就抛 CheckError 说明原因。"""
    by = {f["id"]: f for f in dossier["fields"]}
    shapes = _shapes(dossier)
    fids = [next((f["id"] for f in dossier["fields"] if f["id"] == x.upper() or f["name"] == x.lower()), "") for x in fields]
    fids = [x for x in fids if x]
    if kind not in ASK_KINDS:
        raise CheckError("--stage ask 要带 --null-of / --dist-of / --implies / --pair 中的一个")
    if kind == "dist_of" and not fids:
        return {"kind": kind, "fields": []}
    if not fids:
        raise CheckError(f"{ASK_KINDS[kind][0]}要指明列（列名或编号）；没找到 {fields}")
    if kind == "pair" and len(fids) != 2:
        raise CheckError("--pair 要给两列，逗号分隔，如 --pair cust_type,cust_type_name")
    for fid in fids:
        shape = shapes.get(fid) or ""
        if kind == "null_of" and not PARTIAL_NULL[0] <= (_null_rate(dossier, fid) or 0) <= PARTIAL_NULL[1]:
            raise CheckError(f"{by[fid]['name']} 的空值率是 {(_null_rate(dossier, fid) or 0):.0%}，不是时有时无的列——空值不跟着谁走，不用问")
        if kind == "dist_of" and shape not in ("measure", "time"):
            raise CheckError(f"{by[fid]['name']} 不是度量 / 时间列（形态 {SHAPE_LABELS.get(shape, shape)}），没有分布可看")
        if kind == "implies" and shape != "enum":
            raise CheckError(f"{by[fid]['name']} 不是枚举 / 标签列（形态 {SHAPE_LABELS.get(shape, shape)}），没有蕴含可看")
    return {"kind": kind, "fields": fids}


def ask_statements(dossier: dict, target: str, scope: str, dialect: str = "") -> list:
    """按需出题：dossier["asks"] 里每条请求 → 语句。结果照常按编号记，事实整理进 facts。"""
    de = dossier.get("data_evidence") or {}
    if not de.get("rows"):
        return []
    shapes = _shapes(dossier)
    by = {f["id"]: f for f in dossier["fields"]}
    out = []
    for n, ask in enumerate(dossier.get("asks") or []):
        kind, fids = ask.get("kind"), [x for x in ask.get("fields") or [] if x in by]
        if not fids and kind != "dist_of":
            continue
        label = ASK_KINDS[kind][0]
        if kind == "null_of":
            x = by[fids[0]]["name"]
            dets = _enum_fields(dossier, shapes, roles=("dimension", "relation", "label"), max_distinct=30)[:24]
            for k, chunk in enumerate(_pack(dets, lambda f: (_distinct(dossier, f["id"]) or 1) + 1, ASK_ROWS)):
                parts = [f"SELECT '{f['name']}' AS col, {_cast(f['name'], dialect)} AS v, COUNT(*) AS n, COUNT({x}) AS nn\n"
                         f"FROM {target}{_where(scope)} GROUP BY {_cast(f['name'], dialect)}" for f in chunk]
                out.append({"round": 3, "kind": "nullby", "key": f"nullby_{fids[0]}_{k}", "field_ids": [fids[0]],
                            "ask": ask, "purpose": f"{label}：{x} 的空值跟着谁走——按 {', '.join(f['name'] for f in chunk[:4])}… 看",
                            "sql": "\nUNION ALL\n".join(parts)})
        elif kind == "dist_of":
            cols = [by[i] for i in fids] or [f for f in dossier["fields"] if shapes.get(f["id"]) == "measure"]
            for k, chunk in enumerate(_chunks(cols, 12)):
                parts = []
                for f in chunk:
                    col = f["name"]
                    if shapes.get(f["id"]) == "time":
                        parts.append(f"SELECT '{col}' AS col, COUNT(*) AS n, MIN({col}) AS p01, MAX({col}) AS p99, "
                                     f"SUM(CASE WHEN {col} > CURRENT_DATE THEN 1 ELSE 0 END) AS future\nFROM {target}{_where(scope)}")
                        continue
                    where = f"{col} IS NOT NULL" + (f" AND ({scope})" if scope else "")
                    pct = ", ".join(f"MAX(CASE WHEN rn <= cnt * {p} THEN {col} END) AS p{int(p * 100):02d}" for p in _PCT)
                    parts.append(f"SELECT '{col}' AS col, COUNT(*) AS n, AVG({col}) AS avg, SUM({col}) AS sum, {pct}, 0 AS future\n"
                                 f"FROM (SELECT {col}, ROW_NUMBER() OVER (ORDER BY {col}) AS rn, COUNT(*) OVER () AS cnt\n"
                                 f"      FROM {target} WHERE {where}) x")
                out.append({"round": 3, "kind": "quant", "key": f"dist_{n}_{k}", "field_ids": [f["id"] for f in chunk],
                            "ask": ask, "purpose": f"{label}：{', '.join(f['name'] for f in chunk)}（分位数、均值、合计）",
                            "sql": "\nUNION ALL\n".join(parts)})
        elif kind == "implies":
            f0 = by[fids[0]]["name"]
            others = [f for f in _enum_fields(dossier, shapes, roles=("label",), max_distinct=12) if f["id"] != fids[0]][:20]
            for k, chunk in enumerate(_pack(others, lambda f: ((_distinct(dossier, f["id"]) or 2) * (_distinct(dossier, fids[0]) or 2)), ASK_ROWS)):
                parts = []
                for f in chunk:
                    a, b = _cast(f0, dialect), _cast(f["name"], dialect)
                    parts.append(f"SELECT '{f0}|{f['name']}' AS pair, {a} AS a, {b} AS b, COUNT(*) AS n\n"
                                 f"FROM {target}{_where(scope)} GROUP BY {a}, {b}")
                out.append({"round": 3, "kind": "implies", "key": f"implies_{fids[0]}_{k}", "field_ids": [fids[0]],
                            "ask": ask, "purpose": f"{label}：{f0} 和 " + ", ".join(f["name"] for f in chunk),
                            "sql": "\nUNION ALL\n".join(parts)})
        elif kind == "pair":
            a, b = by[fids[0]]["name"], by[fids[1]]["name"]
            ca, cb = _cast(a, dialect), _cast(b, dialect)
            out.append({"round": 3, "kind": "pair", "key": f"pair_{fids[0]}_{fids[1]}", "field_ids": fids, "ask": ask,
                        "purpose": f"{label}：{a} 和 {b} 的对应表", "round": 3,
                        "sql": f"SELECT '{a}>{b}' AS pair, {ca} AS code, {cb} AS lbl, COUNT(*) AS n\nFROM {target}{_where(scope)} "
                               f"GROUP BY {ca}, {cb}\nORDER BY n DESC {_limit(dialect, 80)}"})
    return out


def standard_checks(dossier: dict, target: str, scope: str, manual: dict = None) -> list:
    """标准检查：按说明书里的声明起草 SQL + 主张。说明书有了才出；记下结果时和模型自己的检查一样算真假、一样编号。

    现在只有一条：粒度键唯一（声明了没有唯一键的，主张写成"确实重复"）。枚举取值完整、码值↔名称一对一
    由画像的事实直接判（check_manual 里），不用再查。
    """
    if not isinstance(manual, dict):
        return []
    by = {f["id"]: f for f in dossier["fields"]}
    grain = [str(i or "").strip().upper() for i in ((manual.get("row") or {}).get("grain_fields") or []) if isinstance(i, str)]
    grain = [i for i in grain if i in by]
    cols = [by[i]["name"] for i in grain]
    if not cols:
        return []
    no_key = (manual.get("row") or {}).get("unique_key") is False
    where = _where(scope)
    sql = (f"SELECT (SELECT COUNT(*) FROM (SELECT DISTINCT {', '.join(cols)} FROM {target}{where})) AS key_cnt, "
           f"(SELECT COUNT(*) FROM {target}{where}) AS row_cnt")
    return [{"round": 3, "kind": "check", "key": "check_grain", "check_kind": "唯一性", "field_ids": grain,
             "claim": "key_cnt < row_cnt" if no_key else "key_cnt = row_cnt",
             "purpose": f"粒度键（{', '.join(cols)}）{'确实重复' if no_key else '唯一'}吗——工具按说明书声明起草",
             "sql": sql}]


# 语句的档与优先级：must = 全景（必做，计入完成度）；ask = 第二档（模型问到了才出）；check = 标准检查（按说明书声明起草）
TIERS = {"must": "必做", "ask": "第二档", "check": "标准检查"}
PRIORITY_LABELS = {0: "P0 行数与粒度键", 1: "P1 每列的取值", 2: "P2 列间关系", 3: "P3 追查"}


def _tier_of(s: dict) -> tuple:
    kind = s.get("kind") or ""
    if kind == "check":
        return "check", 9
    if kind in ("nullby", "quant", "implies", "pair"):
        return "ask", 8
    if kind in ("rows", "columns") or (kind == "key" and not str(s.get("key") or "").startswith("add_")):
        return "must", 0
    if kind in ("freq", "map"):
        return "must", 1
    if kind in ("fd", "mutex"):
        return "must", 2
    return "must", 3


def statement_ledger(dossier: dict) -> dict:
    """画像的账（只有一本）：每条语句的状态、完成度。

    status  logged  已记结果｜pending 待跑｜skipped 跳过（带原因，--stage profile --skip）
    必做（全景）的语句才计入完成度；第二档和标准检查单列。被跳过的语句后来又记了结果，按已记算。
    """
    de = dossier.get("data_evidence") or {}
    stmts = (dossier.get("profile_script") or {}).get("statements") or []
    skipped = (dossier.get("profile_ledger") or {}).get("skipped") or {}
    done = de.get("statements") or {}
    rows = []
    for s in stmts:
        sid = s["id"]
        if sid in done:
            status, reason = "logged", ""
        elif sid in skipped:
            status, reason = "skipped", str(skipped[sid].get("reason") or "")
        else:
            status, reason = "pending", ""
        rows.append({"id": sid, "kind": s.get("kind", ""), "field_ids": list(s.get("field_ids") or []),
                     "tier": s.get("tier") or _tier_of(s)[0],
                     "priority": s.get("priority") if s.get("priority") is not None else _tier_of(s)[1],
                     "purpose": s.get("purpose", ""), "status": status, "reason": reason,
                     "error": next((e["error"] for e in de.get("errors") or [] if e.get("id") == sid), ""),
                     "logged_at": (done.get(sid) or {}).get("logged_at", "")})
    must = [r for r in rows if r["tier"] == "must"]
    n_done = sum(1 for r in must if r["status"] == "logged")
    n_skip = sum(1 for r in must if r["status"] == "skipped")
    pending = [r["id"] for r in must if r["status"] == "pending"]
    pending.sort(key=lambda i: (next((r["priority"] for r in must if r["id"] == i), 9), i))
    return {"rows": rows, "total": len(must), "done": n_done, "skipped": n_skip, "pending": pending,
            "complete": bool(must) and not pending,
            "completion": round((n_done + n_skip) / len(must), 4) if must else None,
            "ask": sum(1 for r in rows if r["tier"] == "ask"), "check": sum(1 for r in rows if r["tier"] == "check")}


FACT_LABELS = {"freq": "频次表", "quant": "分位", "nullby": "条件非空", "implies": "标签蕴含", "pair": "两列对应",
               "map": "码值↔名称", "fd": "函数依赖", "mutex": "互斥", "key": "粒度键分析", "columns": "列指标", "rows": "行数"}
STATUS_LABELS = {"logged": "已记", "pending": "待跑", "skipped": "已跳过", "none": "不适用"}


def fact_status(dossier: dict, fid: str, kind: str) -> str:
    """某一列的某类事实现在是什么状态：logged 已记｜pending 待跑（语句出了、结果没记）｜skipped 跳过｜none 没出过这条语句。
    没跑的写"待跑"，不写"没记"——两回事。"""
    rows = (dossier.get("data_evidence") or {}).get("profile", {}).get("statements") if (dossier.get("data_evidence") or {}).get("profile") else []
    hits = [r for r in rows or [] if r.get("kind") == kind and fid in (r.get("field_ids") or [])]
    if not hits:
        return "none"
    if any(r["status"] == "logged" for r in hits):
        return "logged"
    if all(r["status"] == "skipped" for r in hits):
        return "skipped"
    return "pending"


def next_batch(ledger: dict, size: int = 8) -> list:
    """下一批该跑的：待跑的必做语句，按优先级、编号排，每批不超过 size 条。"""
    return ledger["pending"][:max(1, size)]


def _record(columns: list, row: list) -> dict:
    return {str(c).strip().lower(): v for c, v in zip(columns, row)}


def build_profile_script(dossier: dict, dialect: str = "", scope: str = "", manual: dict = None) -> dict:
    """画像脚本（只含事实，不含任何带判断的查询）。

    第一轮一定有（行数、各列的存在性与形态）；记下后出第二档之外的那一档（粒度键、取值、函数依赖、互斥、码值↔名称）；
    看结果才出得了的追查（粒度键不唯一时加哪一列）；模型问到的（--stage ask：条件非空、分位、标签蕴含、两列对应）；
    说明书有了再出标准检查。记下结果后会再调一次这个函数：编号按第一次出现的顺序派、只增不减。
    每条语句带指纹：脚本变了，旧结果对不上会被要求重跑。
    """
    a = dossier["asset"]
    target = a["target_full"]
    dialect = dialect or dossier.get("provenance", {}).get("dialect") or "dws"
    stmts = (round1_statements(dossier, target, scope, dialect) + round2_statements(dossier, target, scope, dialect)
             + followup_statements(dossier, target, scope) + ask_statements(dossier, target, scope, dialect)
             + standard_checks(dossier, target, scope, manual))
    # 编号按"第一次出现"的顺序派、只增不减：之前脚本里有的语句（种类、键、SQL 都一样）沿用旧编号，新语句接着往后排——
    # 后来出的追查、标准检查不会把早先语句的编号挤掉，记过的结果永远对得上
    prev = {(s.get("kind"), s.get("key") or "", s.get("sql")): s["id"] for s in (dossier.get("profile_script") or {}).get("statements") or []
            if s.get("id")}
    taken = {i for i in prev.values()}
    for s in stmts:
        old = prev.get((s.get("kind"), s.get("key") or "", s.get("sql")))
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
        s["tier"], s["priority"] = _tier_of(s)
    must = [s for s in stmts if s["tier"] == "must"]
    return {
        "schema_version": "0.4", "kind": "profile",
        # 全景两步：第一步 prepare 时就出全（DDL 就能定的）；第二步第一步记完后按形态规则追加。两步都是必做
        "plan": {"upfront": sum(1 for s in must if s["priority"] == 0), "must": len(must),
                 "ask": sum(1 for s in stmts if s["tier"] == "ask"), "check": sum(1 for s in stmts if s["tier"] == "check")},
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
             "-- 结果按编号存成 profile/results/编号.json，再 --stage log-profile --result-file profile/results 记下",
             ""]
    for s in script["statements"]:
        lines.append(f"-- [{s['id']}] {s['purpose']}")
        lines.append(s["sql"].rstrip() + ";")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
def write_script_files(script: dict, folder) -> list:
    """每条语句一个文件：文件名带序号、语句编号和种类；只有语句本身（第一行就是 SELECT，不带注释、不带分号）——
    给只认单条语句的库访问工具直接执行。重新生成后不再有的旧文件会清掉，免得被执行。"""
    ensure_readonly(script)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for i, s in enumerate(script["statements"], 1):
        kind = re.sub(r"[^A-Za-z0-9_]+", "_", str(s.get("kind") or "stmt"))[:24]
        p = folder / f"{i:02d}_{s['id']}_{kind}.sql"
        p.write_text(s["sql"].strip() + "\n", encoding="utf-8")
        out.append(p)
    names = {p.name for p in out}
    for old in folder.glob("*.sql"):
        if old.name not in names:
            old.unlink()
    return out



# ═══════════════════════════════════════════════════════════════
# 结果文本解析
# ═══════════════════════════════════════════════════════════════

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



# ═══════════════════════════════════════════════════════════════
# 主张：模型写一句，工具算真假
# ═══════════════════════════════════════════════════════════════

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


def _fn_name(node: ast.Call) -> str:
    """调用的是什么函数（只认直接写名字的调用）。isnull / notnull 是 is null 的函数写法。"""
    return node.func.id.lower() if isinstance(node.func, ast.Name) else ""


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


def make_check(dossier: dict, purpose: str, sql: str, tables: list, fields=None, kind: str = "",
               claim: str = "", scope: str = "", logged_at: str = "") -> dict:
    """模型自己的一次检查 → 记录条目（未判）。缺目的 / SQL / 结果、主张写法认不出时抛 CheckError。"""
    purpose, sql, claim = str(purpose or "").strip(), str(sql or "").strip(), str(claim or "").strip()
    if not purpose:
        raise CheckError("要写目的（--purpose）：这次检查想确认什么")
    if not sql:
        raise CheckError("要带 SQL 原文（--sql 或 --sql-file）")
    table = _first_table(tables, "结果为空：没有解析到任何表（需要 dbkit 的 JSON，或表头一行 + 数据行）")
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


# ═══════════════════════════════════════════════════════════════
# 画像语句的结果：按语句编号记
# ═══════════════════════════════════════════════════════════════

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
# 把一笔检查说清楚：结论、原因、数据实际是什么
# ═══════════════════════════════════════════════════════════════

def _fmt_val(v) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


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
    """一笔检查的内容指纹：SQL、主张（空白归一）——类型和目的只是标签，不参与。同一句 SQL、同一句主张就是同一笔检查：
    不管记几次、排在第几位、目的怎么写，指纹都一样（工具起草的标准检查和模型自己写的同一笔检查，不会记成两笔）。"""
    text = prefix + "|".join(" ".join(str(entry.get(k) or "").split()) for k in ("sql", "claim"))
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


ENUM_MAX = 50            # 去重数不超过这个的列按枚举看（频次表列得全）
ID_SHARE = 0.9           # 去重数达到行数的这个比例，按标识看
TEXT_MAX_LEN = 64        # 去重数接近行数的字符串列：最长不超过这个长度算标识，再长算文本

SHAPES = ("all_null", "constant", "enum", "id", "text", "measure", "time", "other")
SHAPE_LABELS = {"all_null": "恒空", "constant": "常量", "enum": "枚举", "id": "标识", "text": "文本",
                "measure": "度量", "time": "时间", "other": "其他", "": "未知"}


def field_shape(fe: dict, f: dict, rows) -> str:
    """一列的数据形态，由第一轮画像的事实定（不看 DDL 类型：VARCHAR 装着 Y/N 就是枚举）。没记画像时为空。"""
    nn, d = _num((fe or {}).get("notnull")), _num((fe or {}).get("distinct"))
    if nn is None or d is None or not rows:
        return ""
    if nn == 0:
        return "all_null"
    if d <= 1:
        return "constant"
    tk = f.get("type_kind") or ""
    if tk in ("date", "datetime"):
        return "time"
    if d <= ENUM_MAX:
        if tk == "number" and (f.get("role_hint") == "measure" or f.get("transform_type") in ("aggregate", "window", "pivot")):
            return "measure"                      # 聚合出来的数取值再少也是度量（账户数 1–9），不是编码
        return "enum"
    if tk == "number":
        return "measure"
    if tk in ("string", "char1", "boolean", "other", ""):
        lo, hi = _num(fe.get("len_min")), _num(fe.get("len_max"))
        fixed = lo is not None and lo == hi and (hi or 0) <= TEXT_MAX_LEN
        if d >= ID_SHARE * rows or (fixed and d >= ID_SHARE * rows / 4):   # 接近唯一、或定长短串且够散：像标识
            return "text" if (hi or 0) > TEXT_MAX_LEN else "id"
        return "text"
    return "other"


def _absorb(de: dict, s: dict, table: dict, dossier: dict, picked: list) -> None:
    """一条画像语句的结果 → 事实。第一轮（rows / columns）直接落到 fields；其余种类先原样留存，由 derive_facts 整理。"""
    kind, cols, rows = s.get("kind", ""), [str(c).strip().lower() for c in table["columns"]], table["rows"]
    if kind == "rows":
        if not rows:
            raise CheckError(f"{s['id']} 没有数据行")
        de["rows"] = _fact(rows[0][0], True)
    elif kind == "columns":
        if not rows:
            raise CheckError(f"{s['id']} 没有数据行（范围内一行都没有？）")
        for c, v in zip(cols, rows[0]):
            picked.append(c)
            m = _FIELD_METRIC_RE.match(c)
            if not m:
                continue
            fid, metric = m.group(1).upper(), m.group(2).lower()
            numeric = metric in ("notnull", "distinct", "blank", "zero", "neg", "avg", "len_min", "len_avg", "len_max") \
                or dossier_kind(dossier, fid) == "number"
            de["fields"].setdefault(fid, {})[metric] = _fact(v, numeric)
    else:
        key = s.get("key") or s.get("field_id") or s.get("id")
        de.setdefault("raw", {}).setdefault(kind, {})[key] = {"sid": s["id"], "columns": table["columns"], "rows": rows}


def dossier_kind(dossier: dict, fid: str) -> str:
    return next((f.get("type_kind") for f in dossier.get("fields") or [] if f["id"] == fid), "")


def derive_facts(de: dict, dossier: dict) -> None:
    """各条语句的结果 → 结构化事实（频次表、码表、函数依赖、互斥、键分析、按需出题的几样）。只认 raw 里有结果的；
    字段编号认不出（列名对不上）的跳过。"""
    facts = {"freq": {}, "map": {}, "fd": {}, "quant": {}, "mutex": [], "co_null": [], "key": {}, "nullby": {}, "implies": {}, "pair": {}}
    de["facts"] = facts
    raw = de.get("raw") or {}
    if not raw:
        de["facts"] = {}
        return
    by_name = {f["name"].lower(): f["id"] for f in dossier.get("fields") or []}
    by_id = {f["id"]: f for f in dossier.get("fields") or []}
    stmts = {s["id"]: s for s in (dossier.get("profile_script") or {}).get("statements") or []}
    total = de.get("rows")

    def _mapping(vals):
        """[(code, label, n)] → 对应表 + 两个方向是不是一对一 + 冲突的码值。"""
        codes, labels = {}, {}
        for c, lbl, n in vals:
            codes.setdefault(c, set()).add(lbl)
            labels.setdefault(lbl, set()).add(c)
        return {"rows": [{"code": c, "label": lbl, "n": int(n or 0)} for c, lbl, n in sorted(vals, key=lambda x: -(x[2] or 0))][:80],
                "fd_ab": all(len(s) == 1 for s in codes.values()), "fd_ba": all(len(s) == 1 for s in labels.values()),
                "violations": [{"code": c, "labels": sorted(str(x) for x in s)} for c, s in codes.items() if len(s) > 1][:10]}

    for r in (raw.get("freq") or {}).values():
        groups = {}
        for row in r["rows"]:
            rec = _record(r["columns"], row)
            groups.setdefault(str(rec.get("col") or "").lower(), []).append((_cell(rec.get("v")), _num(rec.get("n"))))
        for col, vals in groups.items():
            fid = by_name.get(col)
            if not fid or not vals:
                continue
            vals.sort(key=lambda x: (x[0] is None, -(x[1] or 0)))
            tot = sum(n or 0 for _, n in vals)
            top = next(((v, n) for v, n in vals if v is not None), (None, 0))
            listed = [v for v, _ in vals if v is not None]
            facts["freq"][fid] = {"values": [{"v": v, "n": int(n or 0), "share": round((n or 0) / tot, 4) if tot else 0}
                                             for v, n in vals if v is not None][:50],
                                  "null_n": int(sum(n or 0 for v, n in vals if v is None)), "total": int(tot),
                                  "distinct": _num((de.get("fields") or {}).get(fid, {}).get("distinct")) or len(listed),
                                  "listed": len(listed), "top1_share": round((top[1] or 0) / tot, 4) if tot else 0}
    for kind, source in (("map", "map"), ("pair", "pair")):
        for r in (raw.get(source) or {}).values():
            groups = {}
            for row in r["rows"]:
                rec = _record(r["columns"], row)
                groups.setdefault(str(rec.get("pair") or ""), []).append((_cell(rec.get("code")), _cell(rec.get("lbl")), _num(rec.get("n"))))
            for pair, vals in groups.items():
                a, b = (pair.split(">") + [""])[:2]
                fa, fb = by_name.get(a.lower()), by_name.get(b.lower())
                if fa and fb:
                    facts[kind][f"{fa}>{fb}"] = {"a": fa, "b": fb, **_mapping(vals)}
    for key, r in (raw.get("fd") or {}).items():
        a = key.split("#")[0]
        if not r["rows"]:
            continue
        rec = _record(r["columns"], r["rows"][0])
        for c, v in rec.items():
            if c.endswith("__fd"):
                fb = by_name.get(c[:-4])
                if fb:
                    facts["fd"].setdefault(a, {})[fb] = {"holds": _num(v) == 1, "bad_groups": int(_num(rec.get(c[:-4] + "__bad")) or 0)}
    for r in (raw.get("quant") or {}).values():
        for row in r["rows"]:
            rec = _record(r["columns"], row)
            fid = by_name.get(str(rec.get("col") or "").lower())
            if fid:
                facts["quant"][fid] = {k: _num(rec.get(k)) for k in ("n", "avg", "sum", "p01", "p05", "p25", "p50", "p75", "p95", "p99", "future")}
    for key, r in (raw.get("mutex") or {}).items():
        stmt, rec = stmts.get(r["sid"]), (_record(r["columns"], r["rows"][0]) if r["rows"] else {})
        for i, (fa, fb) in enumerate((stmt or {}).get("pairs") or []):
            both, both_null = _num(rec.get(f"p{i:03d}_both")), _num(rec.get(f"p{i:03d}_null"))
            if both is None or both_null is None or not total:
                continue
            if both == 0 and both_null < total:
                facts["mutex"].append([fa, fb, int(both_null)])
            if both + both_null == total and 0 < both_null < total:
                facts["co_null"].append([fa, fb, int(both_null)])
    key = {}
    for r in (raw.get("key") or {}).values():
        stmt = stmts.get(r["sid"]) or {}
        k = stmt.get("key", "")
        rec = _record(r["columns"], r["rows"][0]) if r["rows"] else {}
        if k == "unique":
            key["fields"] = stmt.get("field_ids") or []
            key["key_cnt"] = _num(rec.get("key_cnt"))
            key["unique"] = (key["key_cnt"] == total) if key["key_cnt"] is not None and total is not None else None
        elif k == "drop":
            key["drop"] = {by_name[c[5:]]: (_num(v) == total) for c, v in rec.items() if c.startswith("drop_") and by_name.get(c[5:])}
        elif k.startswith("add_"):
            key.setdefault("add", [])
            key["add"] += [by_name[c[4:]] for c, v in rec.items() if c.startswith("add_") and by_name.get(c[4:]) and _num(v) == total]
        elif k == "part":
            rows_by, keys_by = {}, {}
            for row in r["rows"]:
                rr = _record(r["columns"], row)
                (rows_by if rr.get("kind") == "rows" else keys_by)[str(rr.get("part"))] = _num(rr.get("n"))
            bad = [p for p, n in rows_by.items() if keys_by.get(p) != n]
            key["per_partition"] = {"ok": bool(rows_by) and not bad, "bad": bad[:20], "parts": len(rows_by)}
    if key:
        facts["key"] = key
    # ── 按需出题的几样 ──
    for r in (raw.get("nullby") or {}).values():
        x = ((stmts.get(r["sid"]) or {}).get("field_ids") or [None])[0]
        if not x:
            continue
        groups = {}
        for row in r["rows"]:
            rec = _record(r["columns"], row)
            groups.setdefault(str(rec.get("col") or "").lower(), []).append(
                {"v": _cell(rec.get("v")), "n": int(_num(rec.get("n")) or 0), "nn": int(_num(rec.get("nn")) or 0)})
        for col, vals in groups.items():
            a = by_name.get(col)
            if a and vals:
                for v in vals:
                    v["null_rate"] = round(1 - v["nn"] / v["n"], 4) if v["n"] else None
                facts["nullby"].setdefault(x, {})[a] = vals
    for r in (raw.get("implies") or {}).values():
        groups = {}
        for row in r["rows"]:
            rec = _record(r["columns"], row)
            groups.setdefault(str(rec.get("pair") or ""), []).append((_cell(rec.get("a")), _cell(rec.get("b")), int(_num(rec.get("n")) or 0)))
        for pair, vals in groups.items():
            a, b = (pair.split("|") + [""])[:2]
            fa, fb = by_name.get(a.lower()), by_name.get(b.lower())
            if fa and fb:
                facts["implies"].setdefault(fa, {})[fb] = {"cells": [{"a": x, "b": y, "n": n} for x, y, n in vals]}
def judge(dossier: dict, entries: list, known: dict = None) -> dict:
    """按记录整体重算 → dossier["data_evidence"]（可重复执行）。

    data_evidence = {
      checks:  [{id: C001, check_kind, fields, purpose, sql, claim, columns, rows, holds, note, actual}],
      profile: {rows, columns_profiled, logged_at, missing_metrics, statements: [{id, kind, tier, priority, purpose, status, reason}],
                total, done, skipped, pending, complete, completion, ask, check} | None（画像的账，见 statement_ledger），
      surprises: [{id: U3f9c, text, fields, role}]（意外清单，编号 = 内容指纹）,
      rows:    行数 | None,
      fields:  {Fxxx: {notnull, distinct, min, max, len_*, blank, zero, neg, null_rate, shape}}（来自第一轮画像）,
      facts:   第二轮画像的事实（derive_facts），
      statements: {S001: {logged_at, rows}}（已记结果的画像语句），
      errors:  [{id, error}],
      ids:     {内容指纹: 编号}（编号按内容派生，见 _id_factory；删掉的检查编号不复用）
    }
    画像语句的结果按语句编号记，同一个编号只认最近一次；结果和当前语句对不上（指纹不同）的记成错误、要求重跑。
    语句带主张的（工具按说明书起草的标准检查）和模型自己记的检查一样算真假、一样编号。
    同一笔检查在记录里出现多次，只留最近的一次、编号不变。
    """
    known = dict(known if known is not None else (dossier.get("data_evidence") or {}).get("ids") or {})
    de = {"checks": [], "profile": None, "rows": None, "fields": {}, "facts": {}, "raw": {}, "statements": {},
          "errors": [], "ids": known}
    cid = _id_factory(known, "C")
    stmts = {s["id"]: s for s in (dossier.get("profile_script") or {}).get("statements") or []}
    latest, checks_in = {}, []
    for e in entries:                                  # 编号按记录顺序派：先过一遍，把每笔的编号定下来
        if not isinstance(e, dict):
            de["errors"].append({"id": cid({}, "error"), "error": "记录不是 JSON 对象"})
        elif e.get("type") == "statement":
            latest[str(e.get("sid") or "").upper()] = e
        elif e.get("type") == "profile":
            de["errors"].append({"id": cid(e, "error"),
                                 "error": "旧版的整段画像记录：现在画像按语句编号一条一条记（profile/results/S001.json），"
                                          "重新 --stage log-profile --result-file profile/results"})
        else:
            checks_in.append((cid(e), e))
    picked, logged_at, std_checks = [], "", []
    for sid, s in stmts.items():
        e = latest.get(sid)
        if not e:
            continue
        error = ""
        try:
            if e.get("fingerprint") and s.get("fingerprint") and e["fingerprint"] != s["fingerprint"]:
                raise CheckError(f"{sid} 的结果对不上当前语句（画像脚本重新生成过）：重新执行 profile/ 下这一条再记")
            _absorb(de, s, {"columns": e.get("columns") or [], "rows": e.get("rows") or []}, dossier, picked)
            de["statements"][sid] = {"logged_at": e.get("logged_at", ""), "rows": len(e.get("rows") or [])}
            logged_at = max(logged_at, e.get("logged_at", ""))
            if s.get("claim"):
                std = {"type": "check", "check_kind": s.get("check_kind") or "", "fields": s.get("field_ids") or [],
                       "purpose": s.get("purpose") or "", "scope": s.get("scope") or "", "sql": s.get("sql") or "",
                       "claim": s.get("claim") or "", "columns": e.get("columns") or [], "rows": e.get("rows") or [],
                       "note": "", "logged_at": e.get("logged_at", ""), "standard": True}
                std_checks.append((cid(std), std))
        except CheckError as ex:      # 单条坏记录不拖垮整体
            error = str(ex)
        except Exception as ex:
            error = f"{type(ex).__name__}: {ex}"
        if error:
            de["errors"].append({"id": sid, "error": error})
    # ── 第一轮：逐列事实 + 空值率 + 形态 ──
    rows = de.get("rows")
    if rows:
        for fe in de["fields"].values():
            nn = _num(fe.get("notnull"))
            if nn is not None:
                fe["null_rate"] = round(max(0.0, 1 - nn / rows), 4)
    by_id = {f["id"]: f for f in dossier.get("fields") or []}
    for fid, fe in de["fields"].items():
        fe["shape"] = field_shape(fe, by_id.get(fid) or {}, rows)
    # ── 第一轮对账：脚本里该有的指标，结果里缺了哪些（按别名点名，不悄悄丢）──
    done_cols = [s for s in stmts.values() if s.get("kind") == "columns" and s["id"] in de["statements"]]
    expected = [m for s in done_cols for m in s.get("metrics") or []]
    got = {str(c).strip().lower() for c in picked}
    missing = [m for m in expected if str(m).strip().lower() not in got]
    ledger = statement_ledger({**dossier, "data_evidence": de, "profile_script": dossier.get("profile_script")})
    de["profile"] = ({"rows": rows, "columns_profiled": len(picked), "logged_at": logged_at, "missing_metrics": missing,
                      "statements": ledger["rows"], "total": ledger["total"], "done": ledger["done"], "skipped": ledger["skipped"],
                      "pending": ledger["pending"], "complete": ledger["complete"], "completion": ledger["completion"],
                      "ask": ledger["ask"], "check": ledger["check"]}
                     if de["statements"] else None)
    derive_facts(de, dossier)
    # 意外清单编号（按内容派生，U01…）：每条意外要有下文——被说明书引用解释、写进 conflicts，或 --stage profile --dismiss
    de["surprises"] = sorted(({**s, "id": _surprise_id(s)} for s in surprises({**dossier, "data_evidence": de})),
                              key=lambda s: s["id"])
    # ── 检查：模型记的 + 工具起草的标准检查，同一套算法；同一笔（SQL 和主张一样）只留一笔，以模型记的为准 ──
    by_fp = {}
    for entry_id, e in std_checks + checks_in:
        error = ""
        try:
            if not isinstance(e, dict):
                raise CheckError("检查记录不是 JSON 对象")
            entry = {"id": entry_id, **{k: e.get(k) for k in
                    ("check_kind", "fields", "purpose", "scope", "sql", "claim", "columns", "rows", "note", "logged_at")}}
            entry["fields"] = list(entry["fields"] or [])
            if e.get("standard"):
                entry["standard"] = True
            ex = explain_claim(entry["claim"] or "", {"columns": entry["columns"] or [], "rows": entry["rows"] or []})
            entry["holds"], entry["actual"], entry["claim_type"] = ex["holds"], ex["actual"], ex["claim_type"]
            if entry["claim"]:
                entry["note"] = ex["note"] or (f"{ex['skipped']} 行的值为空，没参与判断" if ex["skipped"] else "") \
                    if not entry["note"] else entry["note"]
            by_fp[fingerprint(entry)] = entry
        except CheckError as ex:      # 单条坏记录不拖垮整体
            error = str(ex)
        except Exception as ex:
            error = f"{type(ex).__name__}: {ex}"
        if error:
            de["errors"].append({"id": cid(e if isinstance(e, dict) else {}, "error"), "error": error})
    de["checks"] = list(by_fp.values())
    dossier["data_evidence"] = de
    return de


# ── 说明书这一侧问「有没有数据支撑」──

def _surprise_id(s: dict) -> str:
    """意外的编号 = 内容指纹（角色 + 文本的哈希前 4 位，如 U3f9c）：同一条意外不管重判几次、不管画像按什么顺序记，编号都一样；
    内容变了就是另一条，编号不会被别的内容复用。说明书引用它、--dismiss 它，都靠这个。"""
    return "U" + hashlib.sha1(f"surprise|{s.get('role', '')}|{s['text']}".encode("utf-8")).hexdigest()[:4]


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
    """这一列记过的实际取值：画像频次表（按次数降序，最多 20 个），没有就看作单列检查的结果。"""
    de = dossier.get("data_evidence") or {}
    freq = ((de.get("facts") or {}).get("freq") or {}).get(fid)
    if freq:
        return [v["v"] for v in freq.get("values", []) if v.get("v") is not None][:20]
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
    """按第一轮画像给每列打形态标记（恒空/常量/二值/单列唯一）。没记画像或行数未知时不打。"""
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
    return _fmt_val(v)


def _names(dossier: dict, ids) -> str:
    by = {f["id"]: f["name"] for f in dossier["fields"]}
    return ", ".join(by.get(i, i) for i in (ids or [])) or "—"


def _holds_text(c: dict) -> str:
    h = c.get("holds")
    if not c.get("claim"):
        return "只留证，不判"
    actual = "；".join(c.get("actual") or [])
    if h is True:
        return f"成立（{actual}）" if actual else "成立"
    if h is False:
        return f"不成立（{actual}）" if actual else "不成立"
    return f"判不了（{c.get('note') or '—'}）"


def render_verification_report(dossier: dict, grain_ids=None) -> str:
    """数据检查报告 markdown：画像进度、粒度键、检查记录（不成立的数据实际是什么）、判不了的记录。"""
    de = dossier.get("data_evidence") or {}
    checks = de.get("checks") or []
    gs = grain_status(dossier, grain_ids)
    grain_text = {True: f"成立（{gs['check_id']}）", False: f"不成立（{gs['check_id']}）",
                  None: "未检查" if not gs["done"] else "判不了"}[gs["holds"]]
    prof = de.get("profile")
    prof_text = (f"行数 {_fmt(de.get('rows'))}｜列指标 {prof['columns_profiled']}｜{ledger_line(prof)}"
                 if prof else "没记画像")
    lines = ["# 数据检查报告", "", f"- 画像：{prof_text}",
             f"- 粒度键（{_names(dossier, grain_ids)}）：{grain_text}" if grain_ids else "- 粒度键：说明书里还没声明",
             f"- 检查 {len(checks)} 笔：成立 {sum(1 for c in checks if c.get('holds') is True)}｜"
             f"不成立 {sum(1 for c in checks if c.get('holds') is False)}｜"
             f"其余只留证或判不了", "", "## 检查记录"]
    if checks:
        lines.append("| 编号 | 类型 | 字段 | 目的 | 主张 | 结论 |")
        lines.append("|---|---|---|---|---|---|")
        for c in checks:
            lines.append(f"| {c['id']} | {c.get('check_kind') or '—'} | {_names(dossier, c.get('fields'))} | "
                         f"{c.get('purpose') or '—'} | {CLAIM_TYPE_LABELS.get(c.get('claim_type'), '')} `{c.get('claim') or '—'}` | {_holds_text(c)} |")
    else:
        lines.append("- 还没有记录任何数据检查")
    failed = [c for c in checks if c.get("holds") is False]
    if failed:
        lines += ["", "## 不成立的检查要有下文",
                  "**恒等式**不成立（唯一、一致、重算）是真发现：数据就是这样 → 改说明书或写进 conflicts，在依据里引用它的编号；"
                  "SQL 写错了 → 重查后交代一句。**阈值**不成立是和预期差得远：改阈值重记（先 `--try` 试算），或照原样落账并在说明书里解释。"
                  "没有下文的，`--stage check` 报缺口。", ""]
        lines += [f"- {c['id']}（{CLAIM_TYPE_LABELS.get(c.get('claim_type'), '')}，{_names(dossier, c.get('fields'))}）：`{c.get('claim')}`；"
                  f"数据实际：{'；'.join(c.get('actual') or [])}" for c in failed]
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
        shapes = {}
        for f in dossier["fields"]:
            shapes.setdefault(((de.get("fields", {}).get(f["id"], {}) or {}).get("shape")) or "", []).append(f["name"])
        if any(shapes):
            lines.append("- 形态：" + " · ".join(f"{SHAPE_LABELS.get(k, k)} {len(v)}" for k, v in sorted(shapes.items(), key=lambda kv: -len(kv[1]))))
    else:
        lines.append("- 没有基础画像记录：用 dbkit 逐个执行 profile/ 下的文件，结果按编号存进 profile/results/，--stage log-profile 记下")
    undecidable = [c for c in checks if c.get("claim") and c.get("holds") is None]
    skipped = [c for c in checks if c.get("holds") is True and c.get("note")]
    if undecidable or skipped or de.get("errors"):
        lines += ["", "## 判不了的记录"]
        lines += [f"- {c['id']}：{c.get('note')}" for c in undecidable]
        lines += [f"- {c['id']}：{c.get('note')}" for c in skipped]
        lines += [f"- {e['id']}：{e['error']}" for e in de.get("errors") or []]
    if prof:
        lines += ledger_section(prof)
    return "\n".join(lines) + "\n"


def ledger_line(prof: dict) -> str:
    """账的一句话：必做 N 条——已记 a｜跳过 b｜待跑 c（完成度 x%）；第二档 d 条；标准检查 e 条。"""
    pct = f"{prof['completion'] * 100:.0f}%" if prof.get("completion") is not None else "—"
    return (f"全景（必做）{prof.get('total', 0)} 条：已记 {prof.get('done', 0)}｜跳过 {prof.get('skipped', 0)}｜待跑 {len(prof.get('pending') or [])}"
            f"｜完成度 {pct}{'（跑完了）' if prof.get('complete') else ''}"
            + (f"｜第二档 {prof['ask']} 条" if prof.get("ask") else "") + (f"｜标准检查 {prof['check']} 条" if prof.get("check") else "") + ")")


def ledger_section(prof: dict) -> list:
    """账的明细：每条语句一行（编号、优先级、做什么、状态；跳过的带原因；报错的带错）。"""
    rows = prof.get("statements") or []
    if not rows:
        return []
    L = ["", "## 画像的账（每条语句的状态）", "", "| 编号 | 优先级 | 做什么 | 状态 | 备注 |", "|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: ({"must": 0, "check": 1, "ask": 2}.get(r.get("tier"), 3), r.get("priority", 9), r["id"])):
        note = r.get("reason") or r.get("error") or ""
        label = {"must": PRIORITY_LABELS.get(r.get("priority"), "必做"), "ask": "第二档", "check": "标准检查"}.get(r.get("tier"), "")
        L.append(f"| {r['id']} | {label} | {_md(r.get('purpose'))} | {STATUS_LABELS.get(r.get('status'), r.get('status'))} | {_md(note)} |")
    return L


# ═══════════════════════════════════════════════════════════════
# 画像报告：事实 / 意外 / 留给你的问题
# ═══════════════════════════════════════════════════════════════

_ROLE_LABELS = {"relation": "关系", "dimension": "维度", "label": "标签", "measure": "度量", "attribute": "属性", "audit": "审计"}
_ROLE_ORDER = {"relation": 0, "dimension": 1, "label": 2, "measure": 3, "attribute": 4, "audit": 5}
_PCT = (0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99)


def _pct(v) -> str:
    return f"{v:.1%}" if isinstance(v, (int, float)) else "—"


def _n2(v) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        if v.is_integer():
            return str(int(v))
        return f"{v:,.2f}".rstrip("0").rstrip(".") if abs(v) < 1e15 else f"{v:.3g}"
    return f"{v:,}" if isinstance(v, int) else str(v)


def _logic_text(dossier: dict, fid: str) -> str:
    f = next((x for x in dossier.get("fields") or [] if x["id"] == fid), {})
    return " ".join([str(f.get("comment") or "")] + [str(e) for e in (f.get("expressions_by_step") or {}).values()]).lower()


def _in_logic(value, text: str) -> bool:
    """这个值在表达式原文 / 注释里找得到吗：引号里的字面量，或独立的词（'1' 不算被 '10' 点到）。"""
    v = str(value).strip()
    if not v:
        return False
    low, vl = text.lower(), v.lower()
    if f"'{vl}'" in low or f'"{vl}"' in low:
        return True
    return re.fullmatch(r"[\w.+-]+", vl) is not None and re.search(r"(?<![\w.])" + re.escape(vl) + r"(?![\w.])", low) is not None


def _norm_value(v) -> str:
    return re.sub(r"\s+", "", str(v)).replace("（", "(").replace("）", ")").casefold()


def _synonyms(values: list) -> list:
    """疑似同义值：去掉大小写 / 空白 / 全半角后相同，或短值之间一个是另一个的一部分。"""
    out = []
    vals = [v for v in values if v is not None and str(v).strip()]
    for i, a in enumerate(vals):
        for b in vals[i + 1:]:
            sa, sb = str(a), str(b)
            na, nb = _norm_value(sa), _norm_value(sb)
            if na == nb or (len(na) <= 6 and len(nb) <= 6 and (na in nb or nb in na) and na != nb):
                out.append((sa, sb))
    return out


def field_summary(de: dict, dossier: dict, fid: str) -> str:
    """一列的画像一行话（事实）。"""
    fe = (de.get("fields") or {}).get(fid) or {}
    facts = de.get("facts") or {}
    shape = fe.get("shape") or ""
    rate = fe.get("null_rate")
    tail = f"｜空值 {_pct(rate)}" if rate else ""
    if shape == "enum":
        fr = facts.get("freq", {}).get(fid)
        if fr:
            vals = "、".join(f"{v['v']} {_n2(v['n'])}（{_pct(v['share'])}）" for v in fr["values"][:8])
            more = f" …共 {fr['distinct']} 个值" if (fr.get("distinct") or 0) > 8 else ""
            return f"枚举 {fr['distinct']} 个值：{vals}{more}" + (f"｜空值 {_n2(fr['null_n'])}" if fr["null_n"] else "")
        st = fact_status(dossier, fid, "freq")                    # 频次表待跑 / 已跳过 / 没出过这条语句——各说各的
        note = {"pending": "频次表待跑", "skipped": "频次表已跳过", "logged": "频次表没记上", "none": "没出频次表"}.get(st, "没出频次表")
        return f"枚举（{note}）去重 {_n2(fe.get('distinct'))}{tail}"
    if shape == "measure":
        base = (f"去重 {_n2(fe.get('distinct'))}｜最小 {_n2(fe.get('min'))}｜最大 {_n2(fe.get('max'))}｜均值 {_n2(_round(fe.get('avg')))}"
                f"｜负数 {_n2(fe.get('neg'))}｜零值 {_n2(fe.get('zero'))}")
        q = facts.get("quant", {}).get(fid)
        if q and q.get("p50") is not None:
            base += f"｜P50 {_n2(q['p50'])}｜P99 {_n2(q['p99'])}"
        return f"度量：{base}{tail}"
    if shape == "id":
        return f"标识：去重 {_n2(fe.get('distinct'))}｜长度 {fe.get('len_min', '—')}–{fe.get('len_max', '—')}{tail}"
    if shape == "text":
        return f"文本：长度 {fe.get('len_min', '—')}–{fe.get('len_max', '—')}（均 {fe.get('len_avg', '—')}）｜去重 {_n2(fe.get('distinct'))}" \
               + (f"｜空白串 {_n2(fe.get('blank'))}" if fe.get("blank") else "") + tail
    if shape == "time":
        q = facts.get("quant", {}).get(fid) or {}
        return f"时间：{fe.get('min', '—')} ~ {fe.get('max', '—')}｜去重 {_n2(fe.get('distinct'))}" \
               + (f"｜未来 {_n2(q.get('future'))}" if q.get("future") is not None else "") + tail
    if shape == "constant":
        val = fe.get("min") if fe.get("min") is not None else fe.get("len_min")
        return f"常量：{val}｜非空 {_n2(fe.get('notnull'))}"
    if shape == "all_null":
        return "恒空（一行都没有值）"
    return f"形态 {shape or '未知'}｜去重 {_n2(fe.get('distinct'))}{tail}"


def _round(v, digits: int = 4):
    if isinstance(v, float):
        return round(v, digits)
    return v


def _null_followers(facts: dict, x: str, by: dict) -> list:
    """x 的空值跟着哪些列走：按需出题（--null-of x）的结果里，有区分度的那些决定因素。"""
    out = []
    for a, vals in (facts.get("nullby", {}).get(x) or {}).items():
        rows_by = [v for v in vals if v["n"] >= 5]
        if not rows_by:
            continue
        hi = max(rows_by, key=lambda v: v["null_rate"] or 0)
        lo = min(rows_by, key=lambda v: v["null_rate"] or 0)
        if (hi["null_rate"] or 0) >= 0.8 and (lo["null_rate"] or 0) <= 0.2:
            out.append({"a": a, "hi": hi, "lo": lo})
    return out


def ask_command(kind: str, names) -> str:
    flag = {"null_of": "--null-of", "dist_of": "--dist-of", "implies": "--implies", "pair": "--pair"}[kind]
    return f"--stage ask {flag} {','.join(names)}"


ROLE_SHAPE_HINTS = {
    ("measure", "enum"): "数值存的其实是分类：改成 标签 或 维度",
    ("dimension", "id"): "它是标识不是分类：改成 关系",
    ("label", "id"): "它是标识不是标签：改成 关系",
    ("label", "text"): "去重数很多，不是标签：规则写错，或它是编码",
    ("attribute", "constant"): "常量列：不是技术列就进矛盾",
    ("relation", "enum"): "只有几个不同的值：它指向的对象很少，还是它其实是分类？",
}

STRONG_MISMATCH = {("measure", "enum"), ("dimension", "id"), ("label", "id"), ("attribute", "constant"), ("label", "text")}


def role_shape_mismatches(dossier: dict, strong_only: bool = False) -> list:
    """角色和形态对不上的列（角色是模型定的，形态是数据定的）：探索中修正角色的信号。

    强的（数值度量其实只有几个值、维度其实是标识、属性是常量）进意外清单；弱的（关系列只有几个值）只进问题。
    """
    de = dossier.get("data_evidence") or {}
    cands = (dossier.get("skeleton") or {}).get("identity_candidates") or []
    top = set(cands[0].get("ids") or []) if cands else set()
    out = []
    for f in dossier.get("fields") or []:
        role, shape = f.get("role") or "", ((de.get("fields") or {}).get(f["id"]) or {}).get("shape") or ""
        strong = (role, shape) in STRONG_MISMATCH
        if (role, shape) == ("measure", "enum") and f.get("transform_type") in ("aggregate", "pivot", "window"):
            continue                                  # 聚合出来的数（账户数 1–9）取值少是正常的
        if shape == "all_null" and role != "audit":
            strong, hint = True, "死列：不是技术列就进矛盾"
        elif shape == "constant" and role not in ("audit", "measure") and (role, shape) != ("attribute", "constant"):
            strong, hint = False, "常量列：不是技术列就进矛盾"
        else:
            hint = ROLE_SHAPE_HINTS.get((role, shape))
        if strong_only and not strong:
            continue
        if hint and (strong or not strong_only) and f["id"] not in (top if role == "relation" else set()):
            out.append((f, hint))
    return out


def surprises(dossier: dict, manual: dict = None) -> list:
    """意外清单：工具算得出、现有逻辑解释不了的东西。每条 {text, fields, role}。"""
    de = dossier.get("data_evidence") or {}
    facts, fields = de.get("facts") or {}, de.get("fields") or {}
    by = {f["id"]: f for f in dossier.get("fields") or []}
    out = []

    def add(text, fids=(), role=""):
        out.append({"text": text, "fields": list(fids), "role": role})

    for f, hint in role_shape_mismatches(dossier, strong_only=True):
        add(f"{f['name']}：角色是{_ROLE_LABELS.get(f.get('role'), f.get('role'))}、数据形态是{SHAPE_LABELS.get((fields.get(f['id']) or {}).get('shape'))}"
            f"——{hint}", [f["id"]])
    for fid, fr in facts.get("freq", {}).items():
        f = by.get(fid) or {}
        if f.get("role") not in ("dimension", "label"):
            continue                                     # 关系 / 属性的值本来就不在本表的逻辑里
        logic = _logic_text(dossier, fid)
        lost = [v for v in fr["values"] if not _in_logic(v["v"], logic)]
        if lost:
            shown = "、".join(f"{v['v']}（{v['n']} 行）" for v in lost[:5])
            add(f"{f.get('name')} 的取值 {shown} 在表达式原文和注释里找不到", [fid], f.get("role"))
        syn = _synonyms([v["v"] for v in fr["values"]])
        if syn:
            add(f"{f.get('name')} 疑似同义值：" + "、".join(f"{a} / {b}" for a, b in syn[:4]), [fid], f.get("role"))
    for kind in ("map", "pair"):
        for fid, m in facts.get(kind, {}).items():
            if m["violations"]:
                add(f"{by.get(m['a'], {}).get('name')} → {by.get(m['b'], {}).get('name')} 不是一对一：" + "；".join(
                    f"{v['code']} 对应 {v['labels']}" for v in m["violations"][:4]), [m["a"], m["b"]])
    for fid, fe in fields.items():
        f = by.get(fid) or {}
        if fe.get("shape") == "measure" and (fe.get("neg") or 0) > 0:
            share = _pct((fe.get("neg") or 0) / de["rows"]) if de.get("rows") else ""
            add(f"{f.get('name')} 有负数 {_n2(fe.get('neg'))} 行（{share}）", [fid], "measure")
        if fe.get("shape") == "measure" and de.get("rows") and (fe.get("zero") or 0) >= 0.5 * de["rows"]:
            add(f"{f.get('name')} 过半是 0（{_n2(fe.get('zero'))} 行）", [fid], "measure")
        if f.get("nullable") is False and (fe.get("null_rate") or 0) > 0:
            add(f"{f.get('name')} DDL 说非空，数据里有空值 {_pct(fe.get('null_rate'))}", [fid])
    for x, others in facts.get("nullby", {}).items():
        for fl in _null_followers(facts, x, by):
            add(f"{by[x]['name']} 的空值跟着 {by[fl['a']]['name']} 走：{by[fl['a']]['name']}={fl['hi']['v']} 时 {fl['hi']['null_rate']:.0%} 为空"
                f"（{fl['hi']['n']} 行）；={fl['lo']['v']} 时 {fl['lo']['null_rate']:.0%} 为空（{fl['lo']['n']} 行）", [x, fl["a"]])
    for fa, fb, n in facts.get("mutex", []):
        add(f"{by.get(fa, {}).get('name')} 和 {by.get(fb, {}).get('name')} 从不同时有值（互斥；同时为空 {n} 行）", [fa, fb])
    for fa, fb, n in facts.get("co_null", []):
        add(f"{by.get(fa, {}).get('name')} 和 {by.get(fb, {}).get('name')} 要么都有值要么都为空（同进同出；同时为空 {n} 行）", [fa, fb])
    for fid, t in facts.get("quant", {}).items():
        if t.get("future"):
            add(f"{by.get(fid, {}).get('name')} 有 {t['future']} 行是未来的日期", [fid])
    k = facts.get("key") or {}
    if k:
        names = ", ".join(by.get(i, {}).get("name", i) for i in k.get("fields") or [])
        if k.get("unique") is False:
            add(f"候选粒度键（{names}）不唯一：去重 {k.get('key_cnt')} / 行数 {de.get('rows')}")
            if k.get("add"):
                add(f"候选粒度键加上 {', '.join(by.get(i, {}).get('name', i) for i in k['add'][:5])} 就唯一了——一行是不是更细一级？")
        extra = [by.get(i, {}).get("name", i) for i, ok in (k.get("drop") or {}).items() if ok]
        if extra:
            add(f"候选粒度键去掉 {', '.join(extra)} 仍然唯一——这一列可能是多余的键（或范围内只有一个取值）")
        if (k.get("per_partition") or {}).get("ok") is False:
            add(f"候选粒度键在 {(k['per_partition'].get('parts') or 0) - len(k['per_partition'].get('bad') or [])} 个分区里唯一、"
                f"{len(k['per_partition']['bad'])} 个分区里不唯一（如 {', '.join(k['per_partition']['bad'][:3])}）")
    if isinstance(manual, dict):
        for e in ((manual.get("metrics") or {}).get("enums") or []):
            if not isinstance(e, dict):
                continue
            fid = str(e.get("field") or "").upper()
            declared = [str((v or {}).get("value")) for v in (e.get("values") or []) if isinstance(v, dict)]
            fr = facts.get("freq", {}).get(fid)
            if fr:
                extra = [v for v in fr["values"] if str(v["v"]) not in declared]
                if extra:
                    shown = "、".join(f"{v['v']}（{v['n']} 行）" for v in extra[:5])
                    add(f"说明书说 {by.get(fid, {}).get('name')} 的取值是 {declared}，数据里还有 {shown}", [fid])
    return out


def questions(dossier: dict, manual: dict = None, limit: int = 80) -> list:
    """留给模型的问题：按 角色 × 事实 套出来的问句，答得了的写进说明书，答不了的自己写 SQL 查；
    要再探的带上出题命令（--stage ask）。"""
    de = dossier.get("data_evidence") or {}
    facts, fields = de.get("facts") or {}, de.get("fields") or {}
    by = {f["id"]: f for f in dossier.get("fields") or []}
    cands = (dossier.get("skeleton") or {}).get("identity_candidates") or []
    top = set(cands[0].get("ids") or []) if cands else set()
    out = []

    def add(role, text, fids=()):
        out.append({"role": role, "text": text, "fields": list(fids)})

    for fid, fr in facts.get("freq", {}).items():
        f = by.get(fid) or {}
        role, name = f.get("role") or "attribute", f.get("name")
        logic = _logic_text(dossier, fid)
        lost = [v for v in fr["values"] if not _in_logic(v["v"], logic)] if role in ("dimension", "label") else []
        if lost:
            add(role, f"{name} 的值 {'、'.join(str(v['v']) for v in lost[:4])} 在表达式和注释里都没有——什么意思？"
                       "（码表、注释、问业务；查清了写进 metrics.enums）", [fid])
        if fr["top1_share"] >= 0.95:
            add(role, f"{name} 有 {_pct(fr['top1_share'])} 都是 {fr['values'][0]['v']}——这个范围内它还有区分度吗？", [fid])
        if fr["null_n"] and fr["null_n"] < 0.5 * fr["total"]:
            add(role, f"{name} 有 {fr['null_n']} 行为空——空算一类吗？（没分类 / 未采集）", [fid])
        if role == "label":
            vals = [str(v["v"]).lower() for v in fr["values"]]
            if not set(vals) <= {"y", "n", "0", "1", "true", "false", "是", "否"}:
                add("label", f"{name} 是标签，取值却有 {vals[:6]}——是等级而不是是否？或是两种写法混用？", [fid])
    labels = [f for f in dossier["fields"] if f.get("role") == "label"]
    if len(labels) >= 2 and not facts.get("implies"):
        add("label", f"{len(labels)} 个标签之间谁推出谁、谁和谁互斥（如 is_vip=Y 的行 is_active 是不是都 Y）？"
                     f"想知道就问一个：{ask_command('implies', [labels[0]['name']])}（一次看它和所有别的标签）")
    for fid, fe in fields.items():
        f = by.get(fid) or {}
        role, name, rate = f.get("role") or "attribute", f.get("name"), fe.get("null_rate") or 0
        if fe.get("shape") == "measure":
            if (fe.get("neg") or 0) > 0:
                add("measure", f"{name} 有负数 {_n2(fe.get('neg'))} 行——什么业务会产生负数？知道的话写一笔检查证明它（如 负数行的类型都是 xx）", [fid])
            if de.get("rows") and (fe.get("zero") or 0) >= 0.5 * de["rows"]:
                add("measure", f"{name} 过半是 0——是没有业务都记 0，还是空值被填成了 0？（空值率 {_pct(rate)}）", [fid])
            if fe.get("distinct") and de.get("rows") and fe["distinct"] <= 12 and f.get("transform_type") not in ("aggregate", "pivot", "window"):
                add("measure", f"{name} 是度量却只有 {fe['distinct']} 个不同的值——它是不是其实是个分类？", [fid])
        if rate >= 0.01 and role in ("attribute", "relation", "measure"):
            followers = _null_followers(facts, fid, by) if facts.get("nullby", {}).get(fid) else []
            if followers:
                fl = followers[0]
                add(role, f"{name} 的空值率 {rate:.0%}，跟着 {by[fl['a']]['name']} 走：={fl['hi']['v']} 时 {fl['hi']['null_rate']:.0%} 为空"
                           f"——把空值含义写进族里（不适用 / 没采集）", [fid, fl["a"]])
            elif fid in (facts.get("nullby") or {}):
                add(role, f"{name} 的空值率 {rate:.0%}，不跟着任何一个枚举列走（都问过了）——是没采集、还是跟着范围外的列走？写进族的 nullable_meaning，或自己写 SQL 查", [fid])
            else:
                add(role, f"{name} 的空值率 {rate:.0%}——空是什么意思？它跟着谁走？（{ask_command('null_of', [name])}；"
                           "答清了写进族的 nullable_meaning）", [fid])
        if role == "relation" and de.get("rows") and fe.get("distinct") and fid not in top:
            add("relation", f"{name} 指向哪个对象？平均每个被指向对象 {de['rows'] / fe['distinct']:.1f} 行"
                            + (f"；空值率 {rate:.0%}——没建立关系的行是什么情况？" if rate else "")
                            + ("；只有几个不同的值——它指向的对象很少，还是它其实是分类？" if fe.get("shape") == "enum" else ""), [fid])
        if role == "dimension" and fe.get("distinct") and de.get("rows") and fe["distinct"] >= 0.9 * de["rows"]:
            add("dimension", f"{name} 当维度看，却几乎每行一个值——它是不是其实是标识（关系）？", [fid])
    for key, m in facts.get("map", {}).items():
        if m["violations"]:
            add("dimension", f"{by.get(m['a'], {}).get('name')} → {by.get(m['b'], {}).get('name')} 的对应不是一对一（"
                             + "；".join(f"{v['code']} 对应 {v['labels']}" for v in m["violations"][:3]) + "）——哪个对？是历史值还是脏数据？",
                [m["a"], m["b"]])
    for a, others in facts.get("fd", {}).items():
        deps = [b for b, r in others.items() if r["holds"] and (by.get(b) or {}).get("role") in ("dimension", "label", "attribute")]
        if deps and (by.get(a) or {}).get("role") in ("dimension", "relation") and a not in top:
            add("dimension", f"{by[a]['name']} 决定 {', '.join(by[b]['name'] for b in deps[:5])}（每个取值只对应它们的一个值）——是层级吗？写进说明书",
                [a] + deps[:5])
    for s in surprises(dossier, manual):
        if "不唯一" in s["text"] or "就唯一了" in s["text"] or "不是一对一" in s["text"] or "死列" in s["text"]:
            first = next((by[i] for i in s["fields"] if i in by), {})
            out.append({"role": s["role"] or first.get("role") or "attribute", "text": s["text"] + "——解释它，或写进 conflicts", "fields": s["fields"]})
    seen, uniq = set(), []
    for q in out:
        key = (q["role"], q["text"])
        if key not in seen:
            seen.add(key)
            uniq.append(q)
    return uniq[:limit]


_U_ID_RE = re.compile(r"\bU[0-9a-f]{4}\b")


def cited_u_ids(manual) -> list:
    """说明书（任何位置的文本）引用到的意外编号，去重、保序。"""
    out = []
    for m in _U_ID_RE.finditer(json.dumps(manual, ensure_ascii=False) if manual is not None else ""):
        if m.group(0) not in out:
            out.append(m.group(0))
    return out


def open_surprises(dossier: dict, manual=None) -> list:
    """还没有下文的意外：没被说明书引用、也没被标为不是问题的。"""
    dismissed = (dossier.get("profile_ledger") or {}).get("dismissed") or {}
    cited = set(cited_u_ids(manual)) if isinstance(manual, dict) else set()
    return [s for s in (dossier.get("data_evidence") or {}).get("surprises") or [] if s["id"] not in dismissed and s["id"] not in cited]


def render_profile_report(dossier: dict, manual: dict = None) -> str:
    """画像报告（给模型读）：进度 → 意外清单 → 留给你的问题 → 每列一行事实 → 粒度键分析 → 依赖与联动。"""
    de = dossier.get("data_evidence") or {}
    facts, prof = de.get("facts") or {}, de.get("profile") or {}
    by = {f["id"]: f for f in dossier.get("fields") or []}
    script = dossier.get("profile_script") or {}
    L = [f"# 画像报告：{dossier['asset']['name']}", "",
         f"- 行数 {_n2(de.get('rows')) if de.get('rows') is not None else '未取到'}（范围：{script.get('scope') or '全表'}）"
         + (f"｜{ledger_line(prof)}" if prof else "｜画像：还没记")]
    L += ledger_section(prof) if prof else []
    if prof and prof.get("missing_metrics"):
        L += ["", f"第一轮的列指标缺 {len(prof['missing_metrics'])} 个（结果被截断或格式不认）：{', '.join(prof['missing_metrics'][:8])}"
              "——重跑缺指标所在的那条语句"]
    if not de.get("rows"):
        L += ["", "还没记画像：全景第一步的语句已经出全（P0）——用 dbkit 逐个执行 profile/ 下的文件，结果（JSON）按编号存成 profile/results/S001.json，"
              "`--stage log-profile --result-file profile/results` 记下；或 `--stage profile --run` 让脚本自己跑"]
        return "\n".join(L) + "\n"
    # ── 意外 ──
    ss = list(de.get("surprises") or [])
    seen = {s["text"] for s in ss}
    ss += [{**s, "id": _surprise_id(s)} for s in surprises(dossier, manual) if s["text"] not in seen]   # 和说明书对出来的意外（声明了取值却对不上）也在
    ss.sort(key=lambda s: s["id"])
    dismissed = (dossier.get("profile_ledger") or {}).get("dismissed") or {}
    cited = set(cited_u_ids(manual)) if isinstance(manual, dict) else set()
    open_ = [s for s in ss if s["id"] not in dismissed and s["id"] not in cited]
    L += ["", f"## 意外清单（{len(ss)} 条：已有下文 {len(ss) - len(open_)} 条、还没有下文 {len(open_)} 条）",
          "工具算得出、现有逻辑解释不了的。每条要有下文：在说明书某条的 evidence 里写它的编号并解释，或写进 conflicts（evidence 里写编号），"
          "或 `--stage profile --dismiss 编号 --reason \"…\"` 标为不是问题。没有下文的，`--stage check` 会报缺口。", ""]
    L += [f"- {'**' if s['id'] in open_ else ''}{s['id']} {s['text']}{'**' if s['id'] in open_ else ''}"
          + (f"（已标为不是问题：{dismissed[s['id']].get('reason', '')}）" if s["id"] in dismissed else "")
          + ("" if s["id"] not in open_ else "——还没有下文") for s in ss] or ["- 没有发现意外"]
    # ── 问题 ──
    qs = questions(dossier, manual)
    L += ["", f"## 留给你的问题（{len(qs)} 条）",
          "按角色套出来的问句：答得了的写进说明书（含义、空值含义、码表、矛盾），答不了的自己写 SQL 查；"
          "带 `--stage ask` 的是第二档——问到了才出题（条件非空、分位、标签蕴含、两列对应），执行后 `--stage log-profile` 记下。", ""]
    for role in [r for r in _ROLE_ORDER if any(q["role"] == r for q in qs)]:
        L.append(f"### {_ROLE_LABELS[role]}")
        L += [f"- {q['text']}" for q in qs if q["role"] == role]
        L.append("")
    # ── 事实 ──
    L += ["## 每列一行（按角色）"]
    for role in _ROLE_ORDER:
        fs = [f for f in dossier["fields"] if f.get("role") == role]
        if not fs:
            continue
        L += ["", f"### {_ROLE_LABELS[role]}（{len(fs)} 列）", "| 列 | 中文名 | 形态 | 画像 |", "|---|---|---|---|"]
        for f in fs:
            L.append(f"| {f['name']} | {_md(f.get('comment'))} | {SHAPE_LABELS.get((de.get('fields') or {}).get(f['id'], {}).get('shape') or '', '未知')} | "
                     f"{_md(field_summary(de, dossier, f['id']))} |")
    # ── 键 ──
    k = facts.get("key") or {}
    if k:
        names = ", ".join(by.get(i, {}).get("name", i) for i in k.get("fields") or [])
        L += ["", f"## 粒度键分析（候选：{names}）",
              f"- 范围内去重 {_n2(k.get('key_cnt'))} / 行数 {_n2(de.get('rows'))} → " + {True: "唯一", False: "不唯一", None: "判不了"}[k.get("unique")]]
        if k.get("drop"):
            L.append("- 去掉任一列后仍唯一：" + (", ".join(by[i]["name"] for i, ok in k["drop"].items() if ok) or "无"))
        if k.get("add") and k.get("unique") is False:
            L.append("- 加上这一列就唯一：" + ", ".join(by[i]["name"] for i in k["add"][:8]))
        if k.get("per_partition"):
            L.append(f"- 按分区看：{k['per_partition']['parts']} 个分区，" + ("都唯一" if k["per_partition"]["ok"] else f"{len(k['per_partition']['bad'])} 个不唯一"))
    # ── 依赖与联动 ──
    L += ["", "## 依赖与联动"]
    if facts.get("fd"):
        L.append("### 函数依赖（A 的每个取值只对应 B 的一个值）")
        for a, others in facts["fd"].items():
            held = [by[b]["name"] for b, r in others.items() if r["holds"] and b in by]
            if held:
                L.append(f"- {by.get(a, {}).get('name', a)} → {', '.join(held[:12])}")
        L.append("")
    if facts.get("map") or facts.get("pair"):
        L.append("### 码值 ↔ 名称")
        for m in list(facts["map"].values()) + list(facts.get("pair", {}).values()):
            tag = "一对一" if m["fd_ab"] and m["fd_ba"] else ("码值→名称 一对一" if m["fd_ab"] else "不是一对一")
            L.append(f"- {by.get(m['a'], {}).get('name')} → {by.get(m['b'], {}).get('name')}（{tag}）：" + "、".join(
                f"{r['code']}={r['label']}（{r['n']}）" for r in m["rows"][:12]) + (" …" if len(m["rows"]) > 12 else ""))
        L.append("")
    nullby = [(x, fl) for x in facts.get("nullby", {}) for fl in _null_followers(facts, x, by)]
    if nullby:
        L.append("### 条件非空（按需出题的结果）")
        for x, fl in nullby:
            vals = facts["nullby"][x][fl["a"]]
            L.append(f"- {by[x]['name']} 跟着 {by[fl['a']]['name']} 走：" + "；".join(
                f"={v['v']} 时 {v['null_rate']:.0%} 为空（{v['n']} 行）" for v in sorted(vals, key=lambda v: v['n'], reverse=True)[:6]))
        L.append("")
    if facts.get("implies"):
        L.append("### 标签蕴含（按需出题的结果）")
        for a, others in facts["implies"].items():
            for b, m in others.items():
                bys = {}
                for c in m["cells"]:
                    bys.setdefault(c["a"], {})[c["b"]] = c["n"]
                lines = []
                for av, bs in bys.items():
                    if len(bs) == 1:
                        lines.append(f"{by[a]['name']}={av} → {by[b]['name']}={next(iter(bs))}")
                    elif len(bs) < len({c['b'] for c in m['cells']}):
                        lines.append(f"{by[a]['name']}={av} 时 {by[b]['name']} 不会是 {', '.join(str(x) for x in {c['b'] for c in m['cells']} - set(bs))}")
                if lines:
                    L.append(f"- {'；'.join(lines[:4])}")
        L.append("")
    if facts.get("mutex") or facts.get("co_null"):
        L.append("### 互斥 / 同进同出")
        L += [f"- {by.get(a, {}).get('name')} × {by.get(b, {}).get('name')}：从不同时有值" for a, b, _ in facts["mutex"]]
        L += [f"- {by.get(a, {}).get('name')} × {by.get(b, {}).get('name')}：要空一起空" for a, b, _ in facts["co_null"]]
    L += ["", "## 第二档（问到了才出题）",
          "- 条件非空：某列的空值是不是跟着某个列走 → `--stage ask --null-of 列`",
          "- 分位：度量列的分布 → `--stage ask --dist-of 列`（不带列 = 全部度量列）",
          "- 标签蕴含：谁推出谁、谁和谁互斥 → `--stage ask --implies 列`",
          "- 两列对应：任意两列是不是一对一 → `--stage ask --pair 列A,列B`"]
    return "\n".join(L) + "\n"


def _md(text) -> str:
    return str(text if text is not None else "").replace("|", "｜").replace("\n", " ")
