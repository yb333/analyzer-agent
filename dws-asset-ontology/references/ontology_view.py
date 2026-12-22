#!/usr/bin/env python3
"""ontology_view —— 看证据：证据包的加载、校验与渲染（本体技能里「看」的这一侧）。

证据包由逆向技能 `dws-pipeline-analyzer` 导出（`run.py evidence`，schema 0.2），本技能只读它。
本模块不解析任何 SQL/DDL、不 import 引擎——本体技能零第三方依赖，装到哪都能跑。

只读契约：pack.json 是逆向技能写的，本技能从不改写它；本体自己的可变状态（数据检查记录）
放在同目录的 data_evidence.json（side-car），加载时挂到 pack["data_evidence"] 上。

概要的编排：**事实在前**（资产、列的构成、键与约束、关联与资格、CASE 规则、聚合口径、
窗口函数），工具线索在后并标明「仅供参考」——怎么归族、每列是什么角色，由模型判断。

对外：
    resolve_pack(pack_arg)                 → (工作目录, pack.json 路径)；参数是文件或目录都行
    load_pack(pack_path)                   → pack dict（校验 schema_version；挂上数据证据）
    save_data_evidence(pack, work_dir)     → 只回写 side-car
    render_summary(pack, max_lines)        → 概要 markdown
    filter_fields(...) / render_fields(...) / inspect_pack(...)

Author: 院博
"""

from __future__ import annotations

import json
import re
from pathlib import Path

PACK_FILENAME = "pack.json"
DATA_EVIDENCE_FILENAME = "data_evidence.json"
PACK_SCHEMA_VERSION = "0.2"          # 本技能认的证据包形态；契约变了先升版本、再改这里
PRODUCER = "dws-pipeline-analyzer"   # 证据包的生产方（导出入口：run.py evidence）

# 词表随证据包走（pack["vocab"]）；这里留一份兜底，包里缺了也能渲染
_ROLE_HINT_LABEL = {"identity": "标识", "measure": "度量", "category": "分类", "flag": "标志",
                    "time": "时间", "descriptive": "描述", "technical": "技术", "": ""}
_BASIS_LABELS = {"same_origin": "同源", "same_shape": "同形", "same_naming": "同名形态"}

_SUMMARY_MAX_LINES = 300
_PRIOR_MAX_LINES = 60
_TRANSFORM_GROUPS = (("直取", ("direct",)), ("聚合/透视", ("aggregate", "pivot")),
                     ("窗口", ("window",)), ("条件/兜底/其它加工", ("case_when", "fallback", "expression")),
                     ("常量/变量", ("value",)), ("未知", ("unknown", "")))


class PackError(ValueError):
    """证据包缺失或形态不合约。调用方打印后 exit 2。"""


# ═══════════════════════════════════════════════════════════════
# 加载与落盘（只读契约）
# ═══════════════════════════════════════════════════════════════

def resolve_pack(pack_arg) -> tuple:
    """--pack 参数（pack.json 的路径，或它所在的目录）→ (工作目录, pack.json 路径)。"""
    p = Path(str(pack_arg or "").strip()).expanduser()
    if p.is_dir():
        work, pack_path = p, p / PACK_FILENAME
    else:
        work, pack_path = p.parent, p
    if not pack_path.exists():
        raise PackError(
            f"找不到证据包 {pack_path}——先用逆向技能 {PRODUCER} 导出：\n"
            "  python {" + PRODUCER + " 技能目录}/run.py evidence --dir {制品目录} --output ./output/\n"
            "  再把它的 stdout 里 `pack:` 那一行的路径交给 --pack")
    return work, pack_path


def asset_dir_of(work_dir: Path) -> Path:
    """说明书该放哪：工作目录是 {资产目录}/_internal/evidence 时放资产目录根，否则放工作目录。"""
    work_dir = Path(work_dir)
    return work_dir.parent.parent if work_dir.parent.name == "_internal" else work_dir


def load_pack(pack_path) -> dict:
    """读证据包：校验 schema，挂上数据证据 side-car。pack.json 本身只读。"""
    p = Path(pack_path)
    try:
        pack = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise PackError(f"证据包 {p} 不是合法 JSON：{e}") from e
    version = str(pack.get("schema_version") or "") if isinstance(pack, dict) else ""
    if version != PACK_SCHEMA_VERSION:
        raise PackError(
            f"证据包形态是 schema {version or '（没有 schema_version）'}，本技能需要 {PACK_SCHEMA_VERSION}——"
            f"契约变了，请用逆向技能 {PRODUCER} 重新导出（python run.py evidence --dir … --output …）")
    pack["data_evidence"] = load_data_evidence(p.parent)
    return pack


def data_evidence_path(work_dir) -> Path:
    return Path(work_dir) / DATA_EVIDENCE_FILENAME


def load_data_evidence(work_dir) -> dict:
    """数据证据 side-car（没有就是空账本）。"""
    p = data_evidence_path(work_dir)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"checks": [], "rows": None, "fields": {}, "errors": []}


def save_data_evidence(pack: dict, work_dir) -> Path:
    """判完主张只回写 side-car——pack.json 永不写。"""
    p = data_evidence_path(work_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(pack.get("data_evidence") or {}, ensure_ascii=False, indent=2),
                 encoding="utf-8")
    return p


# ═══════════════════════════════════════════════════════════════
# 小工具
# ═══════════════════════════════════════════════════════════════

def _norm(name: str) -> str:
    return str(name or "").strip().lower()


def _labels(pack: dict) -> tuple:
    v = pack.get("vocab") or {}
    return ({**_ROLE_HINT_LABEL, **(v.get("role_hint") or {})},
            {**_BASIS_LABELS, **(v.get("family_basis") or {})})


def _names_of(pack: dict, ids) -> str:
    by = {f["id"]: f["name"] for f in pack["fields"]}
    return ", ".join(by.get(i, i) for i in (ids or []))


def _count_by(items, key):
    out = {}
    for it in items:
        out[key(it)] = out.get(key(it), 0) + 1
    return out


def _atom_text(a: dict) -> str:
    """条件原子 → 一行文本：data_date >= ${bizdate}（变量）｜stat_cycle IN (CUR, M1)｜x IS NOT NULL。"""
    if not a.get("column") or a.get("value_kind") == "other":
        return a.get("raw") or ""
    col = a["column"] + (f"（外包 {a['wrapped']}）" if a.get("wrapped") else "")
    op, val, kind = a.get("op", ""), a.get("value", ""), a.get("value_kind")
    if op in ("IS NULL", "IS NOT NULL"):
        return f"{col} {op}"
    if kind == "list":
        return f"{col} {op} ({val})"
    if kind in ("subquery", "expr") or op in ("EXISTS", "NOT EXISTS"):
        return a.get("raw") or f"{col} {op} {val}"
    note = {"parameter": "（变量）", "column": "（另一列）"}.get(kind, "")
    return f"{col} {op} {val}{note}"


def _rule_text(rule: dict) -> str:
    """CASE 规则 → 一行：WHEN amt > 100 → A；WHEN amt > 50 AND flag = '1' → B；否则 → C。"""
    parts = []
    for b in rule.get("branches") or []:
        when = " AND ".join(x for x in (_atom_text(a) for a in b.get("when") or []) if x)
        parts.append(f"WHEN {when} {'→' if b.get('then_kind') == 'literal' else '取'} {b.get('then', '')}")
    kind = rule.get("else_kind")
    if kind == "literal":
        parts.append(f"否则 → {rule.get('else', '')}")
    elif kind == "expr":
        parts.append(f"否则 取 {rule.get('else', '')}")
    else:
        parts.append("否则 → NULL（没有 ELSE）")
    return "；".join(parts) + ("；【规则不完整，以表达式原文为准】" if rule.get("partial") else "")


_PLAIN_ARGUMENT_RE = re.compile(r"[\w$]+(?:\.[\w$]+)?|\*")     # 单列引用（t.bal / bal）或 *


def _is_plain_argument(a: dict) -> bool:
    """聚合参数是不是单列（SUM(t.bal)）。CASE … END、ABS(x) 之类都算表达式。"""
    return _PLAIN_ARGUMENT_RE.fullmatch(str(a.get("argument") or "")) is not None


def _agg_text(a: dict) -> str:
    return (a.get("func", "") + ("(DISTINCT " if a.get("distinct") else "(")
            + a.get("argument", "") + ")") + (" OVER (…)" if a.get("window") else "")


def _scope_text(pack: dict, scope_id: str) -> str:
    """聚合范围 → 一行：步骤 2 主查询｜分组键：cust_id, region_id｜过滤：stat_cycle IN (…)。"""
    s = next((x for x in pack.get("scopes") or [] if x.get("id") == scope_id), None)
    if not s:
        return f"范围 {scope_id}（证据包里没有这个范围的细节）"
    where = f"步骤 {str(s.get('step_id') or '').split('_')[-1]}" + (
        f" 的 CTE {s['cte']}" if s.get("cte") else " 主查询")
    gb = ", ".join(s.get("group_by") or []) or "无分组"
    flt = "；".join(x for x in (_atom_text(a) for a in s.get("filters") or []) if x)
    return f"{where}｜分组键：{gb}" + (f"｜过滤：{flt}" if flt else "")


def _is_literal_rule(f: dict) -> bool:
    rule = f.get("case_rules")
    return bool(rule) and all(b.get("then_kind") == "literal" for b in rule.get("branches") or [])


# ═══════════════════════════════════════════════════════════════
# 概要（模型每次都读）
# ═══════════════════════════════════════════════════════════════

def render_summary(pack: dict, max_lines: int = _SUMMARY_MAX_LINES) -> str:
    """概要 markdown：事实在前，工具线索在后并标明「仅供参考」——判断由模型做。"""
    a, c, sk = pack["asset"], pack["constraints"], pack["skeleton"]
    fields = pack["fields"]
    role_label, basis_label = _labels(pack)
    L = [f"# 语义证据概要：{a['name']}", "", "## 资产（事实）"]
    L.append(f"- 目标表：`{a['target_full']}`" + (f"（{a['table_comment']}）" if a["table_comment"] else ""))
    L.append(f"- 归属：项目 {a['project_code'] or '未知'} / 业务责任人 {a['business_owner'] or '未知'} / "
             f"分层 {a['layer'] or '未知'} / 数据源 {a['data_source'] or '未知'}")
    w = a["write"]
    L.append(f"- 写入形态：{w['label'] or '未知'}（{w['detail'] or '—'}）")
    if a.get("schedule"):
        L.append(f"- 调度：{a['schedule']['type'] or '未知频率'}（cron `{a['schedule']['cron']}`，"
                 f"任务 {a['schedule']['task_name']}）")
    else:
        L.append("- 调度：未提供 LTS 制品")
    L.append(f"- 分区：{(a['partition']['method'] + ' ') if a['partition']['method'] else ''}"
             f"{', '.join(a['partition']['columns']) or '无/未知'}｜分布键：{', '.join(a['distribute_columns']) or '无/未知'}")
    multi = [f for f in fields if len(f.get("producing_steps") or []) > 1]
    L.append(f"- 证据完备度：DDL {'有' if c['ddl_present'] else '无'} / DQ {'有' if c['dq_present'] else '无'} / "
             f"字段 {len(fields)} 列" + (f"（其中 {len(multi)} 列由多个步骤写入：多场景或双链）" if multi else ""))
    L.append("")
    L.append("## 列的构成（事实）")
    tg = _count_by(fields, lambda f: f["transform_type"])
    L.append("- 按转换类型：" + " · ".join(f"{label} {sum(tg.get(t, 0) for t in types)}"
                                         for label, types in _TRANSFORM_GROUPS
                                         if sum(tg.get(t, 0) for t in types)))
    og = _count_by(fields, lambda f: ", ".join(f["origin_tables"]) or "常量/变量")
    L.append("- 按来源表：" + " · ".join(f"{k}（{v} 列）" for k, v in sorted(og.items(), key=lambda kv: -kv[1])))
    kg = _count_by(fields, lambda f: f["type_kind"] or "未知")
    L.append("- 按类型族：" + " · ".join(f"{k} {v}" for k, v in sorted(kg.items(), key=lambda kv: -kv[1])))
    L.append(f"- 出现在关联条件里的列：{_names_of(pack, sk['reference_field_ids']) or '无'}")
    gb = sorted(f["name"] for f in fields if f["usage"]["group_by"])
    L.append(f"- 分组键列：{', '.join(gb) or '无'}")
    const = [f for f in fields if f["constant_like"]]
    if const:
        L.append("- 常量/变量列：" + " · ".join(f"{f['name']}={f['expression'].split(' AS ')[0]}" for f in const))
    L.append("")
    L.append("## 键与约束（事实）")
    L.append(f"- DDL 主键：{', '.join(c['pk']) or '无'}｜唯一键："
             f"{'; '.join('(' + ', '.join(u) + ')' for u in c['unique_keys']) or '无'}｜"
             f"非空列：{', '.join(c['not_null']) or '无'}")
    for fk in c["foreign_keys"]:
        L.append(f"- 外键：({', '.join(fk['columns'])}) → {fk['ref_table']} ({', '.join(fk['ref_columns'])})")
    for d in c["dq"]:
        extra = f"（唯一检查列：{', '.join(d['unique_columns'])}）" if d.get("unique_columns") else ""
        L.append(f"- 质量规则 {d['rule_number']} {d['rule_name']}［{d['check_type']}/{d['alert_level']}］{extra}：`{d['sql']}`")
    if not c["dq"]:
        L.append("- 质量规则：未提供 DQ 制品")
    L.append("")
    L.append("## 关联与资格（事实）")
    for r in pack.get("relations") or []:
        other = f"；其他条件：{'；'.join(r['other_conditions'])}" if r.get("other_conditions") else ""
        L.append(f"- {r['step_id']} {r['join_type']}：{r['condition']}{other}（{r['left']['table']} ↔ {r['right']['table']}；"
                 f"落到目标表的列：{_names_of(pack, r['carried_field_ids']) or '无'}）")
    for q in pack.get("qualifiers") or []:
        L.append(f"- {q['step_id']} 过滤条件：{'；'.join(q['predicates'])}")
        atoms = [x for x in (_atom_text(a) for a in q.get("atoms") or []) if x]
        if atoms:
            L.append(f"  - 条件原子：{'；'.join(atoms)}")
    if not pack.get("relations") and not pack.get("qualifiers"):
        L.append("- 无")
    L.append("")
    L.append("## CASE 规则（事实）")
    literal_ids = {f["id"] for f in fields if _is_literal_rule(f)}
    ruled = [f for f in fields if f.get("case_rules")]
    pivots = [f for f in ruled if f["id"] not in literal_ids]
    for f in [x for x in ruled if x["id"] in literal_ids][:40]:
        L.append(f"- {f['name']}（{f['id']}）：{_rule_text(f['case_rules'])}")
    if len(literal_ids) > 40:
        L.append(f"  - 另有 {len(literal_ids) - 40} 列，用 `--stage inspect --search CASE` 或 `--stage fields --expressions` 看")
    if pivots:
        L.append(f"- 另有 {len(pivots)} 列是「条件取值」形态（THEN 是列或表达式，常见于行转列）："
                 f"例 {pivots[0]['name']}：{_rule_text(pivots[0]['case_rules'])}")
    if not ruled:
        L.append("- 没有 CASE 规则")
    L.append("")
    L.append("## 聚合口径（事实）")
    agg_fields = [f for f in fields if f.get("aggregates")]
    for sid in sorted({a["scope_id"] for f in agg_fields for a in f["aggregates"]}):
        L.append(f"- 范围 `{sid}`：{_scope_text(pack, sid)}")
    groups = {}
    for f in agg_fields:
        for ag in f["aggregates"]:
            groups.setdefault((ag["func"], bool(ag.get("distinct")), bool(ag.get("window")),
                               ag["scope_id"]), []).append((f, ag))
    for (fn, dist, win, sid), items in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        plain = [(f, ag) for f, ag in items if _is_plain_argument(ag)]
        exprs = [(f, ag) for f, ag in items if not _is_plain_argument(ag)]
        shown = lambda pairs, n: "、".join(f"{_agg_text(ag)} → {f['name']}" for f, ag in pairs[:n])  # noqa: E731
        head = f"- {'窗口聚合 ' if win else ''}{fn}{' DISTINCT' if dist else ''}：{len(items)} 列（范围 `{sid}`）"
        if not exprs:
            L.append(head + "——" + shown(items, 12) + ("…" if len(items) > 12 else ""))
        elif not plain:
            L.append(head + "——参数都是表达式，例 " + shown(exprs, 2))
        else:
            L.append(head + f"——参数是单列的 {len(plain)} 列：" + shown(plain, 8)
                     + f"；参数是表达式的 {len(exprs)} 列，例 " + shown(exprs, 2))
    if not agg_fields:
        L.append("- 没有聚合列")
    wins = [f for f in fields if f.get("windows")]
    if wins:
        L.append("")
        L.append("## 窗口函数（事实）")
        for f in wins[:20]:
            for wd in f["windows"]:
                order = ", ".join(f"{c}{' DESC' if d else ''}" for c, d in zip(wd["order_by"], wd["order_desc"]))
                L.append(f"- {f['name']}（{f['id']}）：{wd['func']} OVER (PARTITION BY {', '.join(wd['partition_by']) or '—'}"
                         + (f" ORDER BY {order}" if order else "") + ")")
    pu = pack.get("prior_understanding") or {}
    if pu.get("present"):
        L += ["", "## 过程视角的理解（假设，未核实）",
              f"来自逆向技能 /analyze 的 AI 增强精修（{pu.get('source_file') or '来源未注明'}）。"
              "那是另一个视角写下的理解，**不是证据**：可以当作待验证的假设，结论以证据和数据为准。"]
        L += ["> " + ln if ln.strip() else ">" for ln in str(pu.get("text") or "").splitlines()[:_PRIOR_MAX_LINES]]
    L.append("")
    L.append("## 工具线索（仅供参考，可能不准——怎么归族、每列是什么角色、一行是什么，由你判断）")
    hint = sk.get("row_type_hint") or {}
    L.append(f"- 行类型线索：{hint.get('kind')}（依据：{'；'.join(hint.get('bases') or []) or '不足'}）")
    for cand in sk["identity_candidates"]:
        L.append(f"- 被键/分组/窗口点名的列 [{', '.join(cand['names'])}]：{'、'.join(cand['base_labels'])}"
                 f"（{'；'.join(cand['sources'])}）")
    rh = _count_by(fields, lambda f: f["role_hint"] or "无")
    L.append("- 列名形态线索：" + " · ".join(f"{role_label.get(k, k)} {v}" for k, v in sorted(rh.items(), key=lambda kv: -kv[1])))
    L.append(f"- 族候选 {len(pack['families'])} 个（同源 / 同形 / 同名形态至少两条成立的聚在一起）：")
    for fam in pack["families"][:20]:
        fixed = "、".join(t.split(":", 1)[1] for t in fam["fixed_tokens"])
        axis = " × ".join(x["label"] for x in fam["axis"])
        L.append(f"  - {fam['id']}：{len(fam['member_ids'])} 列，{'+'.join(basis_label.get(b, b) for b in fam['basis'])}，"
                 f"固定词 {fixed or '无'}，变化轴 {axis or '—'}，例 {fam['member_names'][0]}")
    L.append("")
    L.append("## 数据检查")
    de = pack.get("data_evidence")
    if de and de.get("checks"):
        L.append(f"- 已记录 {len(de['checks'])} 笔检查，行数 {de.get('rows') if de.get('rows') is not None else '未取到'}"
                 "——明细见 `verification_report.md`")
    else:
        L.append("- 还没有记录数据检查：以上全部只是静态证据")
    L.append("")
    L.append("## 下一步")
    L.append("- 看列清单（可按来源表、转换类型、用法筛）：`--stage fields --from ods_cust --usage join`；加 `--json` 拿原始记录")
    L.append("- 看单列全部证据：`--stage inspect --field F012`；看族候选成员：`--stage inspect --family G01`")
    return _truncate(L, max_lines)


def _truncate(lines: list, max_lines: int) -> str:
    if len(lines) <= max_lines:
        return "\n".join(lines) + "\n"
    keep = lines[:max_lines - 4]
    return ("\n".join(keep)
            + f"\n\n（概要超长已截断：共 {len(lines)} 行，保留前 {max_lines - 4} 行；"
              f"其余用 `--stage fields` / `--stage inspect` 定向下钻）\n")


# ═══════════════════════════════════════════════════════════════
# 字段清单与探查（按需读）
# ═══════════════════════════════════════════════════════════════

def filter_fields(pack: dict, from_table: str = "", transform: str = "", type_kind: str = "",
                  usage: str = "", hint: str = "", search: str = "") -> list:
    """按条件筛字段（都是对事实的筛选，不含判断）。条件之间是与的关系。"""
    fr, tr, tk, us, ht, kw = (str(x or "").strip().lower() for x in
                              (from_table, transform, type_kind, usage, hint, search))
    out = []
    for f in pack["fields"]:
        if fr and not any(fr in t for t in f["origin_tables"]):
            continue
        if tr and f["transform_type"] != tr:
            continue
        if tk and (f["type_kind"] or "unknown") != tk:
            continue
        if us and not f["usage"].get(us):
            continue
        if ht and (f["role_hint"] or "none") != ht:
            continue
        if kw and not (kw in f["name"] or kw in f["comment"].lower() or kw in f["expression"].lower()):
            continue
        out.append(f)
    return out


def render_fields(fields: list, total: int = None, expressions: bool = False, limit: int = 400,
                  pack: dict = None) -> str:
    """字段清单 markdown（一行一列的紧凑表；expressions=True 时每列附表达式、口径与规则）。"""
    total = len(fields) if total is None else total
    role_label, _ = _labels(pack or {})
    L = [f"# 字段清单（筛出 {len(fields)} 列" + (f"，共 {total} 列" if total != len(fields) else "") + "）"]
    if fields:
        L += ["| 编号 | 列名 | 中文名 | 类型 | 转换 | 来源表 | 键 | 使用 | 列名线索 |",
              "|---|---|---|---|---|---|---|---|---|"]
        for f in fields[:limit]:
            keys = "".join(x for x, ok in (("主", f["is_pk"]), ("唯", f["is_unique"]),
                                           ("分", f["is_partition"]), ("布", f["is_distribute"])) if ok) or "—"
            use = " ".join(f"{label}{f['usage'][k]}" for label, k in
                           (("关联", "join"), ("过滤", "where"), ("分组", "group_by")) if f["usage"].get(k)) or "—"
            src = ", ".join(t.split(".")[-1] for t in f["origin_tables"]) or "常量/变量"
            extra = []
            if f.get("encryption"):
                extra.append(f"加密 {f['encryption']}")
            if f.get("aggregates"):
                extra.append("聚合")
            if f.get("case_pairs"):
                extra.append("CASE")
            elif f.get("case_rules"):
                extra.append("规则")
            if f.get("windows"):
                extra.append("窗口")
            if extra:
                src += "（" + "；".join(extra) + "）"
            L.append(f"| {f['id']} | {f['name']} | {f['comment']} | {f['type'] or '—'} | {f['transform_type']} | "
                     f"{src} | {keys} | {use} | {role_label.get(f['role_hint'], f['role_hint']) or '—'} |")
        if len(fields) > limit:
            L.append(f"| … | 另有 {len(fields) - limit} 列未列出，请缩小筛选条件 | | | | | | | | |")
    if expressions and fields[:limit]:
        L += ["", "## 表达式"]
        for f in fields[:limit]:
            steps = f"（{len(f['producing_steps'])} 个步骤写入）" if len(f.get("producing_steps") or []) > 1 else ""
            L.append(f"- {f['id']} {f['name']}{steps}：`{f['expression']}`")
            for ag in f.get("aggregates") or []:
                scope = f"｜{_scope_text(pack, ag['scope_id'])}" if pack else ""
                L.append(f"  - 口径：{_agg_text(ag)}{scope}")
            if f.get("case_rules"):
                L.append(f"  - 规则：{_rule_text(f['case_rules'])}")
    L.append("")
    return "\n".join(L)


def inspect_pack(pack: dict, family: str = "", field: str = "", search: str = "",
                 limit: int = 60) -> str:
    """按需探查：族候选成员 / 单列全部证据 / 关键字搜索。markdown。"""
    _, basis_label = _labels(pack)
    by_id = {f["id"]: f for f in pack["fields"]}
    if family:
        fam = next((f for f in pack["families"] if f["id"] == family), None)
        if not fam:
            return f"未找到族 {family}"
        lines = [f"# 族候选 {fam['id']}（{len(fam['member_ids'])} 列）——仅供参考",
                 f"- 依据：{'、'.join(basis_label.get(b, b) for b in fam['basis'])}｜来源表：{', '.join(fam['origin_tables']) or '常量'}",
                 f"- 固定词：{'、'.join(t.split(':', 1)[1] for t in fam['fixed_tokens']) or '无'}"
                 f"｜变化轴：{' × '.join(x['label'] for x in fam['axis']) or '—'}",
                 f"- 表达式模板：`{fam['example']}`", ""]
        lines.append(render_fields([by_id[i] for i in fam["member_ids"]], expressions=True, pack=pack))
        return "\n".join(lines) + "\n"
    if field:
        f = by_id.get(field) or next((x for x in pack["fields"] if x["name"] == _norm(field)), None)
        if not f:
            return f"未找到字段 {field}"
        fam_ids = [fm["id"] for fm in pack["families"] if f["id"] in fm["member_ids"]]
        steps = f.get("producing_steps") or [f.get("producing_step")]
        phys = ", ".join(f"{p['table']}.{p['field']}" for p in f["physical_sources"]) or "无（常量/变量）"
        lines = [f"# 字段 {f['id']}：{f['name']}",
                 f"- 中文名：{f['comment'] or '无'}｜类型：{f['type'] or '未知'}（{f['type_kind'] or '未知'}）",
                 f"- 主键 {f['is_pk']}｜唯一 {f['is_unique']}｜分区列 {f['is_partition']}｜"
                 f"分布键 {f['is_distribute']}｜可空 {f['nullable']}",
                 f"- 加密：{f['encryption'] or '无'}｜别名：{f['alias'] or '无'}｜备注：{f['remark'] or '无'}",
                 f"- 转换类型：{f['transform_type']}｜写入步骤：{', '.join(steps)}"
                 + ("（多场景或双链，各步表达式见下）" if len(steps) > 1 else ""),
                 f"- 来源表字段：{phys}",
                 f"- 使用：关联 {f['usage']['join']} / 过滤 {f['usage']['where']} / 分组 {f['usage']['group_by']}",
                 f"- 列名线索（仅供参考）：{(_labels(pack)[0]).get(f['role_hint'], f['role_hint']) or '无'}｜族候选：{', '.join(fam_ids) or '不在任何族里'}",
                 f"- 表达式：`{f['expression']}`"]
        for ag in f.get("aggregates") or []:
            lines.append(f"- 聚合口径：{_agg_text(ag)}｜{_scope_text(pack, ag['scope_id'])}")
        if f.get("case_rules"):
            lines.append(f"- CASE 规则：{_rule_text(f['case_rules'])}")
        if f.get("case_pairs"):
            lines.append(f"- CASE 字面量对：{json.dumps(f['case_pairs'], ensure_ascii=False)}")
        if f.get("windows"):
            lines.append(f"- 窗口：{json.dumps(f['windows'], ensure_ascii=False)}")
        for sid, expr in (f.get("expressions_by_step") or {}).items():
            if sid != steps[0]:
                lines.append(f"  - {sid} 的表达式：`{expr}`")
        de = (pack.get("data_evidence") or {}).get("fields", {}).get(f["id"])
        if de:
            lines.append(f"- 数据证据（画像/取值）：{json.dumps(de, ensure_ascii=False)}")
        return "\n".join(lines) + "\n"
    if search:
        hits = filter_fields(pack, search=search)
        return render_fields(hits, total=len(pack["fields"]), expressions=True, limit=limit, pack=pack)
    return render_summary(pack)
