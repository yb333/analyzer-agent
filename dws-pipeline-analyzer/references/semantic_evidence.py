#!/usr/bin/env python3
"""semantic_evidence —— 语义证据包（资产说明书·语义视角 的证据层）。

定位：把装配核（pipeline_core.run_from_dir）已经算出的事实整理成「每个字段在六个
维度上的证据」+ 骨架候选 + 族候选，供模型起草本体卡。本模块只做装配与判定，
不碰 SQL/DDL 文本解析（结构提取一律走 engine 的纯 AST 函数，见 docs/13 铁律）。

六个维度与取数来源：
    命名  表名/表注释/字段名/中文名/别名/备注   knowledge.meta + catalog + target_fields_raw
    结构  类型/可空/主键/唯一/分区/分布键       engine_ctx.table_catalog
    定义  表达式/转换类型/CASE 取值对/窗口分区   field_mappings + engine.extract_*
    形态  写入方式/加载策略/调度周期/分区列     meta.load_strategy + meta.schedule
    约束  主键/唯一键/外键/非空/质量规则        catalog + dq_rules
    语境  分层/责任人/项目/上下游/关联          topology + data_flow + rules

三值（静态部分）：坐实=两个以上独立依据一致；存疑=只有一个依据在说；矛盾=依据冲突。
数据证据（semantic_verify 回填）进来后，确认程度再升一档——本模块不判数据。

对外：
    build_pack(core)                 → pack dict
    render_summary(pack, max_lines)  → 概要 markdown（模型每次都读的那一份）
    inspect_pack(pack, **selector)   → 族详情/字段详情 markdown（按需读）
    load_pack(path) / save_pack(pack, path)

Author: 院博
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from engine import (_normalize_table_name, _split_predicates,
                    extract_case_literal_pairs, extract_equality_pairs,
                    extract_window_partition, expression_signature)
from schedule_recovery import infer_schedule_type
from ts_export import _PK_NAME_HINTS, _dq_unique_columns, build_write_plan

PACK_SCHEMA_VERSION = "0.1"

# ── 命名形态词表（只是线索；角色由命名 × 类型 × 定义交叉来定）──
_TECHNICAL_NAMES = {"etl_time", "etl_date", "etl_cycle", "etl_batch", "batch_no", "batch_id",
                    "data_src", "data_source", "src_sys", "src_system", "del_flag", "is_delete",
                    "crt_cycle_id", "last_upd_cycle_id", "dw_last_update_date", "load_time",
                    "upd_time", "update_time", "create_time", "created_by", "updated_by"}
_TECHNICAL_PREFIXES = ("etl_", "dw_")
# 时间窗 token：是「变化轴」不是「时间字段」——dep_bal_cur 的 cur 不代表这列是日期
_WINDOW_TOKENS = {"cur", "m1", "m2", "m3", "m6", "m12", "ytd", "mtd", "d1", "w1", "q1", "h1",
                  "prev", "last", "ly", "lm", "ld"}
_TIME_SUFFIXES = {"date", "time", "dt", "day", "mon", "month", "yr", "year", "cycle", "ts",
                  "timestamp"}
_ID_SUFFIXES = {"id", "no", "code", "key", "sn", "seq", "num"}
_CATEGORY_SUFFIXES = {"type", "lvl", "level", "cls", "class", "cat", "category", "status",
                      "stat", "grade", "src", "source", "scope", "kind", "mode", "channel"}
_MEASURE_SUFFIXES = {"amt", "amount", "bal", "balance", "cnt", "count", "qty", "sum", "tot",
                     "total", "avg", "rate", "ratio", "pct", "score", "fee", "price", "txn",
                     "num_cnt", "value", "val"}
_DESCRIPTIVE_SUFFIXES = {"name", "desc", "memo", "remark", "title", "addr", "address", "text",
                         "label", "comment"}
_FLAG_PREFIXES = ("is_", "has_", "flag_")
_FLAG_SUFFIXES = {"flag", "ind", "indicator"}
# 变化轴线索：时间窗 token（族的变化轴命名用）
_TIME_AXIS_TOKENS = {"cur": "当期", "m1": "近1月", "m2": "近2月", "m3": "近3月", "m6": "近6月",
                     "m12": "近12月", "ytd": "年初至今", "mtd": "月初至今", "d": "日", "m": "月",
                     "y": "年", "w": "周"}

_ROLE_HINT_LABEL = {"identity": "标识", "measure": "度量", "category": "分类", "flag": "标志",
                    "time": "时间", "descriptive": "描述", "technical": "技术", "": ""}
_IDENTITY_BASE_LABELS = {"pk": "DDL 主键", "unique": "DDL 唯一键",
                         "dq_unique": "质量规则唯一检查", "merge_on": "MERGE ON 列",
                         "window_partition": "窗口函数分区列", "group_by": "GROUP BY 分组列"}
_BASIS_LABELS = {"same_origin": "同源", "same_shape": "同形", "same_naming": "同名形态"}


# ═══════════════════════════════════════════════════════════════
# 小工具
# ═══════════════════════════════════════════════════════════════

def _norm(name: str) -> str:
    return str(name or "").strip().lower()


def _tokens(name: str) -> list:
    return [t for t in _norm(name).split("_") if t]


def type_kind(type_str: str) -> str:
    """DDL 类型 → 类型族（number/string/char1/date/datetime/boolean/binary/other/''）。"""
    t = str(type_str or "").strip().upper()
    m = re.match(r'([A-Z]+)', t)
    if not m:
        return ""
    head = m.group(1)
    if head in ("NUMBER", "DECIMAL", "NUMERIC", "INT", "INTEGER", "BIGINT", "SMALLINT",
                "TINYINT", "FLOAT", "DOUBLE", "REAL", "SERIAL", "BIGSERIAL", "MONEY"):
        return "number"
    if head in ("VARCHAR", "VARCHAR2", "CHAR", "NCHAR", "NVARCHAR", "NVARCHAR2", "TEXT",
                "STRING", "CLOB", "CHARACTER"):
        if head in ("CHAR", "NCHAR", "CHARACTER") and re.search(r'\(\s*1\s*\)', t):
            return "char1"
        return "string"
    if head == "DATE":
        return "date"
    if head in ("TIMESTAMP", "DATETIME", "TIMESTAMPTZ", "TIME"):
        return "datetime"
    if head in ("BOOLEAN", "BOOL"):
        return "boolean"
    if head in ("BLOB", "BYTEA", "RAW", "VARBINARY", "BINARY"):
        return "binary"
    return "other"


def naming_role_hint(name: str, expr: str = "") -> str:
    """列名形态 → 角色线索（identity/measure/category/flag/time/descriptive/technical/''）。

    先剥掉时间窗 token 再看前后缀：dep_bal_cur → [dep, bal] → 度量；
    is_hold_dep_12m → [is, hold, dep] → 标志。
    """
    low = _norm(name)
    toks = [t for t in _tokens(name) if t not in _WINDOW_TOKENS]
    if not toks:
        return ""
    if low in _TECHNICAL_NAMES or low.startswith(_TECHNICAL_PREFIXES):
        return "technical"
    if toks[0] in ("is", "has") or low.startswith(_FLAG_PREFIXES) or toks[-1] in _FLAG_SUFFIXES:
        return "flag"
    if toks[-1] in _TIME_SUFFIXES:
        return "time"
    if toks[-1] in _ID_SUFFIXES:
        return "identity"
    if toks[-1] in _CATEGORY_SUFFIXES:
        return "category"
    if toks[-1] in _MEASURE_SUFFIXES:
        return "measure"
    if toks[-1] in _DESCRIPTIVE_SUFFIXES:
        return "descriptive"
    # 后缀认不出时看词干里有没有度量词（dep_bal_cur 已被后缀规则覆盖；bal_cur 之类）
    if any(t in _MEASURE_SUFFIXES for t in toks[1:]):
        return "measure"
    return ""


def _axis_label(values: list) -> str:
    labels = [_TIME_AXIS_TOKENS.get(v, v) for v in values]
    return "、".join(labels)


def _field_id(n: int) -> str:
    return f"F{n:03d}"


# ═══════════════════════════════════════════════════════════════
# 证据包
# ═══════════════════════════════════════════════════════════════

def build_pack(core: dict) -> dict:
    """装配核结果 → 语义证据包。

    Args:
        core: pipeline_core.run_from_dir 的返回 dict

    Returns: pack dict（见模块头；schema_version 标记形态）
    """
    knowledge = core["knowledge"]
    ctx = core.get("engine_ctx") or {}
    rules = core.get("rules") or []
    dq_rules = core.get("dq_rules") or []
    meta = knowledge.get("meta", {})
    topology = knowledge.get("topology", {})
    data_flow = knowledge.get("data_flow", {})
    catalog = ctx.get("table_catalog") or {}

    final_schema = str(ctx.get("final_target_schema") or "")
    final_table = str(ctx.get("final_target_table") or "")
    final_full = _norm(_normalize_table_name(final_schema, final_table))
    cat = catalog.get(final_full, {}) or {}
    props = cat.get("__table_props__", {}) or {}

    df_steps = {s.get("step_id"): s for s in (data_flow.get("steps") or [])}
    topo_steps = {s.get("step_id"): s for s in (topology.get("steps") or [])}
    final_step_ids = [sid for sid, s in df_steps.items()
                      if _norm(s.get("target_table")) == final_full]

    # 制品包 TargetFields 的加密/别名/备注（仅 source.target_fields_raw 承载）
    final_rule_codes = {topo_steps[sid].get("rule_code") for sid in final_step_ids if sid in topo_steps}
    tf_raw = {}
    for tf in (knowledge.get("source", {}).get("target_fields_raw") or []):
        if tf.get("rule_code") in final_rule_codes:
            tf_raw[_norm(tf.get("target_field"))] = tf

    # 全步骤的字段使用次数（按字段名）
    usage = defaultdict(lambda: {"join": 0, "where": 0, "group_by": 0})
    join_key_names = set()
    for s in df_steps.values():
        for u in s.get("join_usage") or []:
            usage[_norm(u.get("field"))]["join"] += 1
            join_key_names.add(_norm(u.get("field")))
        for u in s.get("where_usage") or []:
            usage[_norm(u.get("field"))]["where"] += 1
        for u in s.get("groupby_usage") or []:
            usage[_norm(u.get("field"))]["group_by"] += 1

    # ── 字段证据 ──
    fields = []
    by_name = {}
    for f in knowledge.get("field_mappings", {}).get("fields") or []:
        if f.get("producing_step") not in final_step_ids:
            continue
        name = _norm(f.get("target_field"))
        cmeta = cat.get(name, {}) if isinstance(cat.get(name), dict) else {}
        tf = tf_raw.get(name, {})
        lin = (f.get("lineage") or [{}])[0]
        expr = str(lin.get("raw_sql") or "")
        ps = f.get("physical_source") or []
        origin_tables = sorted({_norm(p.get("table")) for p in ps if p.get("table")})
        windows = extract_window_partition(expr)
        rec = {
            "id": "",  # 稍后统一编号
            "name": name,
            "comment": str(f.get("field_comment") or cmeta.get("comment") or tf.get("remark") or ""),
            "type": str(f.get("field_type") or cmeta.get("type") or tf.get("field_type") or ""),
            "type_kind": "",
            "nullable": cmeta.get("nullable", None),
            "is_pk": bool(cmeta.get("is_pk")),
            "is_unique": bool(cmeta.get("is_unique")),
            "is_partition": False,
            "is_distribute": bool(cmeta.get("is_distribute_key")),
            "encryption": str(tf.get("encryption") or ""),
            "alias": str(tf.get("alias") or ""),
            "remark": str(tf.get("remark") or ""),
            "in_target_fields": bool(f.get("in_target_fields")),
            "producing_step": f.get("producing_step"),
            "transform_type": str(f.get("transform_type") or ""),
            "expression": expr,
            "physical_sources": [{"table": _norm(p.get("table")), "field": _norm(p.get("field"))}
                                 for p in ps],
            "origin_tables": origin_tables,
            "usage": dict(usage.get(name, {"join": 0, "where": 0, "group_by": 0})),
            "case_pairs": extract_case_literal_pairs(expr) or None,
            "windows": windows,
            "signature": expression_signature(expr),
            "role_hint": "",
            "variable_like": "${" in expr,
            "constant_like": f.get("transform_type") == "value",
            "audit_like": False,
        }
        rec["type_kind"] = type_kind(rec["type"])
        rec["is_partition"] = name in {c.lower() for c in (props.get("partition_columns") or [])}
        rec["role_hint"] = naming_role_hint(name, expr)
        # 批次变量/常量列：列名像审计列，或值纯粹是批次变量而类型又不是日期——算技术列候选
        rec["audit_like"] = rec["constant_like"] and (
            rec["role_hint"] == "technical"
            or (rec["variable_like"] and rec["type_kind"] not in ("date", "datetime")))
        fields.append(rec)
        by_name[name] = rec
    # 多个步骤写同一张目标表（多场景分区写入、全量+增量双链）时同名列只留一条：
    # 记下全部产出步骤，各步的表达式按步骤留档（首个为准）
    dedup: dict = {}
    for rec in fields:
        prev = dedup.get(rec["name"])
        if prev is None:
            rec["producing_steps"] = [rec["producing_step"]]
            rec["expressions_by_step"] = {rec["producing_step"]: rec["expression"]}
            dedup[rec["name"]] = rec
        else:
            prev["producing_steps"].append(rec["producing_step"])
            prev["expressions_by_step"][rec["producing_step"]] = rec["expression"]
    fields = list(dedup.values())
    for i, rec in enumerate(fields, 1):
        rec["id"] = _field_id(i)
    name_to_id = {r["name"]: r["id"] for r in fields}

    # ── 族候选：先按（来源表集合, 表达式签名）聚簇，再看命名形态 ──
    clusters = defaultdict(list)
    for r in fields:
        clusters[(tuple(r["origin_tables"]), r["signature"])].append(r)
    families, family_of = [], {}
    for (origin_tables, sig), members in clusters.items():
        if len(members) < 2:
            continue
        # 命名形态：同 token 数的成员按「固定位模式」再分组
        patterns = defaultdict(list)
        for m in members:
            patterns[tuple(_tokens(m["name"]))].append(m)
        by_len = defaultdict(list)
        for toks, ms in patterns.items():
            by_len[len(toks)].append((toks, ms))
        for length, groups in by_len.items():
            if length == 0:
                continue
            ms = sorted((m for _, g in groups for m in g), key=lambda m: m["id"])
            if len(ms) < 2:
                continue
            fixed, axis_positions = [], {}
            for pos in range(length):
                vals = sorted({t[pos] for t, _ in groups})
                if len(vals) == 1:
                    fixed.append((pos, vals[0]))
                else:
                    axis_positions[pos] = vals
            bases = []
            if origin_tables:
                bases.append("same_origin")
            if sig and sig not in ("col", "lit_s", "lit_n", "null"):
                bases.append("same_shape")
            if fixed:
                bases.append("same_naming")
            if not bases:
                continue
            fam = {
                "id": "",
                "basis": bases,
                "confirmed": len(bases) >= 2,
                "origin_tables": list(origin_tables),
                "signature": sig,
                "fixed_tokens": [f"{p}:{t}" for p, t in fixed],
                # 变化轴只在命名形态成立（有固定词）时才有意义；纯「同源+同形」的
                # 借来属性块每一段都不一样，说不上轴
                "axis": [{"position": p, "values": v, "label": _axis_label(v)}
                         for p, v in sorted(axis_positions.items())] if fixed else [],
                "member_ids": [m["id"] for m in ms],
                "member_names": [m["name"] for m in ms],
                "example": ms[0]["expression"],
                "comments": [m["comment"] for m in ms[:2] if m["comment"]],
                "type_kinds": sorted({m["type_kind"] for m in ms}),
            }
            families.append(fam)
            for m in ms:
                family_of[m["id"]] = fam
    families.sort(key=lambda x: (-len(x["member_ids"]), x["member_names"][0]))
    for i, fam in enumerate(families, 1):
        fam["id"] = f"G{i:02d}"

    # ── 骨架候选 ──
    id_by_name = name_to_id
    identity = defaultdict(lambda: {"bases": set(), "sources": set()})
    pk = sorted(n for n, r in by_name.items() if r["is_pk"])
    if pk:
        identity[tuple(pk)]["bases"].add("pk")
        identity[tuple(pk)]["sources"].add("DDL 主键")
    for uk in props.get("unique_keys") or []:
        cols = tuple(sorted(c for c in uk if c in by_name))
        if cols and cols != tuple(pk):
            identity[cols]["bases"].add("unique")
            identity[cols]["sources"].add("DDL 唯一键")
    for d in dq_rules:
        if not any(h in str(d.get("rule_name") or "") for h in _PK_NAME_HINTS):
            continue
        cols = _dq_unique_columns(str(d.get("sql") or ""))
        cols = tuple(sorted({c.lower() for c in (cols or []) if c.lower() in by_name}))
        if cols:
            identity[cols]["bases"].add("dq_unique")
            identity[cols]["sources"].add(f"质量规则 {d.get('rule_number')}")
    for sid in final_step_ids:
        step = topo_steps.get(sid, {})
        if str(step.get("delete_mode") or "") == "6":
            plan, _, _ = build_write_plan(step, str(df_steps[sid].get("raw_sql") or ""))
            # MERGE ON 两侧都是同名键（T.cust_id = T1.cust_id），落到目标表是同一列——去重
            cols = tuple(sorted({c.split(".")[-1].lower()
                                 for c in (plan.get("condition_columns") or [])} & set(by_name)))
            if cols:
                identity[cols]["bases"].add("merge_on")
                identity[cols]["sources"].add("MERGE ON")
    for r in fields:
        for w in r["windows"]:
            cols = tuple(sorted({c for c in w.get("partition_by") or [] if c in by_name}))
            if cols:
                identity[cols]["bases"].add("window_partition")
                identity[cols]["sources"].add(f"窗口分区列（{r['name']}）")
    for sid in final_step_ids:
        gb = {_norm(u.get("field")) for u in df_steps[sid].get("groupby_usage") or []}
        gb = tuple(sorted(c for c in gb if c and c in by_name))
        if gb:
            identity[gb]["bases"].add("group_by")
            identity[gb]["sources"].add("GROUP BY")
    # 候选里存在真子集的，超集不是粒度（GROUP BY 里跟着带出的函数依赖属性：
    # 按 cust_id, region_id 分组时 region_name 也必须进 GROUP BY，但不构成身份）
    key_sets = list(identity)
    pruned = [c for c in key_sets
              if not any(set(o) < set(c) for o in key_sets)]
    identity_candidates = []
    # 排序：依据多者在前；依据数相同时主键候选在前；再按列在表里的先后（键列通常声明在前面）
    def _rank(c):
        return (-len(identity[c]["bases"]), 0 if "pk" in identity[c]["bases"] else 1,
                min(int(id_by_name[x][1:]) for x in c))
    for cols in sorted(pruned, key=_rank):
        info = identity[cols]
        identity_candidates.append({
            "names": list(cols), "ids": [id_by_name[c] for c in cols],
            "bases": sorted(info["bases"]),
            "base_labels": [_IDENTITY_BASE_LABELS.get(b, b) for b in sorted(info["bases"])],
            "sources": sorted(info["sources"]),
            "confirmed": len(info["bases"]) >= 2,
        })

    # 时间字段：类型是日期/时间、列名像时间、或是分区列。批次变量本身不算（它多半是技术列）
    time_ids = [r["id"] for r in fields
                if r["type_kind"] in ("date", "datetime") or r["role_hint"] == "time"
                or r["is_partition"]]
    partition_ids = [r["id"] for r in fields if r["is_partition"]]
    measure_ids = [r["id"] for r in fields
                   if r["transform_type"] in ("aggregate", "pivot", "window")
                   or (r["type_kind"] == "number" and r["role_hint"] == "measure")]
    reference_ids = [r["id"] for r in fields if r["name"] in join_key_names]
    technical_ids = [r["id"] for r in fields if r["audit_like"]]

    # ── 关联（各步骤的等值 JOIN）──
    relations = []
    for sid in sorted(df_steps):
        s = df_steps[sid]
        alias_table = {j.get("alias"): _norm(j.get("source_table"))
                       for j in s.get("joins") or [] if j.get("alias")}
        for j in s.get("joins") or []:
            cond = j.get("join_condition") or ""
            if not cond:
                continue
            for left, right in extract_equality_pairs(cond):
                la, lf = left.rsplit(".", 1) if "." in left else ("", left)
                ra, rf = right.rsplit(".", 1) if "." in right else ("", right)
                relations.append({
                    "step_id": sid, "join_type": j.get("join_type"), "condition": cond,
                    "left": {"table": alias_table.get(la, la), "field": _norm(lf)},
                    "right": {"table": alias_table.get(ra, ra), "field": _norm(rf)},
                    # 落到目标表的字段（模型据此判断这条关联是否被资产携带）
                    "carried_field_ids": sorted({name_to_id[x] for x in (lf, rf)
                                                 if _norm(x) in name_to_id}),
                })

    # ── 约束与资格 ──
    dq = []
    for d in dq_rules:
        row = {k: str(d.get(k) or "") for k in ("rule_number", "rule_name", "rule_desc",
                                                "check_type", "alert_level", "sql",
                                                "target_table", "target_schema")}
        if any(h in row["rule_name"] for h in _PK_NAME_HINTS):
            row["unique_columns"] = _dq_unique_columns(row["sql"]) or []
        dq.append(row)
    constraints = {
        "pk": pk,
        "unique_keys": [list(uk) for uk in (props.get("unique_keys") or [])],
        "foreign_keys": list(props.get("foreign_keys") or []),
        "not_null": sorted(r["name"] for r in fields if r["nullable"] is False),
        "dq": dq,
        "dq_present": bool(dq_rules),
        "ddl_present": bool(cat),
    }
    qualifiers = []
    for sid in final_step_ids:
        preds = _split_predicates(df_steps[sid].get("where_clause") or "")
        if preds:
            qualifiers.append({"step_id": sid, "predicates": preds})

    # ── 资产抬头 ──
    schedule_type, cron, task_name = "", "", ""
    for t in ((meta.get("schedule") or {}).get("f_tasks") or []):
        cron = str(t.get("schedule_cron") or "")
        schedule_type = infer_schedule_type(cron)
        task_name = str(t.get("task_name") or "")
        if schedule_type:
            break
    ls = meta.get("load_strategy") or {}
    write_families = Counter()
    for sid in final_step_ids:
        dm = str(topo_steps.get(sid, {}).get("delete_mode") or "")
        write_families[{"6": "merge", "2": "append"}.get(
            dm, "full" if dm in ("1", "3", "4", "5") else "unknown")] += 1
    row_type_hint = _row_type_hint(identity_candidates, dict(write_families),
                                   set(partition_ids), set(time_ids))
    layer = next((t.get("layer") for t in data_flow.get("tables") or []
                  if _norm(t.get("name")) == final_table and t.get("role") == "target"), "")
    rule0 = next((r for r in rules if _norm(r.target_table) == final_table), None)
    asset = {
        "name": raw_name(core),
        "target_schema": final_schema, "target_table": final_table, "target_full": final_full,
        "table_comment": str(meta.get("table_comment") or ""),
        "layer": layer,
        "project_code": getattr(rule0, "project_code", "") if rule0 else "",
        "business_owner": getattr(rule0, "business_owner", "") if rule0 else "",
        "data_source": getattr(rule0, "data_source", "") if rule0 else "",
        "i_view": dict(meta.get("asset_info") or {}) if meta.get("asset_info") else None,
        "steps": [{"step_id": sid, "rule_code": topo_steps.get(sid, {}).get("rule_code"),
                   "rule_name": topo_steps.get(sid, {}).get("rule_name"),
                   "exec_sequence": topo_steps.get(sid, {}).get("exec_sequence"),
                   "delete_mode": topo_steps.get(sid, {}).get("delete_mode"),
                   "delete_mode_label": topo_steps.get(sid, {}).get("delete_mode_label"),
                   "delete_condition": topo_steps.get(sid, {}).get("delete_condition"),
                   "target_table": df_steps[sid].get("target_table"),
                   "writes_final": sid in final_step_ids}
                  for sid in sorted(df_steps)],
        "write": {"strategy": ls.get("strategy", ""), "label": ls.get("label", ""),
                  "detail": ls.get("detail", ""),
                  "families": dict(write_families)},
        "schedule": {"type": schedule_type, "cron": cron, "task_name": task_name} if cron else None,
        "partition": {"method": props.get("partition_method", ""),
                      "columns": list(props.get("partition_columns") or []),
                      "raw": props.get("partition_by", "")},
        "distribute_columns": list(props.get("distribute_columns") or []),
        "unique_keys": [list(uk) for uk in (props.get("unique_keys") or [])],
        "foreign_keys": list(props.get("foreign_keys") or []),
    }

    pack = {
        "schema_version": PACK_SCHEMA_VERSION,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "provenance": {
            "dialect": meta.get("dialect", ""),
            "input": Path(str(core.get("input_path", ""))).name,
            "ddl_files": [Path(p).name for p in (ctx.get("ddl_files") or [])],
            "unrecognized": [list(u) for u in (core.get("asm", {}).get("unrecognized") or [])],
            "warnings": [w.get("title", "") if isinstance(w, dict) else str(w)
                         for w in (knowledge.get("field_mappings", {}).get("warnings") or [])],
        },
        "asset": asset,
        "fields": fields,
        "families": families,
        "skeleton": {
            "identity_candidates": identity_candidates,
            "time_field_ids": time_ids,
            "partition_field_ids": partition_ids,
            "measure_field_ids": measure_ids,
            "reference_field_ids": reference_ids,
            "technical_field_ids": technical_ids,
            "row_type_hint": row_type_hint,
        },
        "relations": relations,
        "constraints": constraints,
        "qualifiers": qualifiers,
        "data_evidence": None,
    }
    return pack


def _row_type_hint(identity_candidates: list, write_families: dict, partition_ids: set,
                   time_ids: set) -> dict:
    """行类型线索（一行的类型）：对象当前态 / 观测 / 事件。

    静态依据三条：粒度键里有没有时间列、写入方式（全量覆写 / MERGE / 追加）、
    时间列是不是分区列。两个以上一致才算坐实——判不出给 unknown，不猜。
    """
    top = identity_candidates[0] if identity_candidates else {"ids": []}
    grain_time = [i for i in top["ids"] if i in time_ids]
    bases, kind = [], ""
    full = write_families.get("full", 0) > 0
    if grain_time and full:
        kind = "observation"
        bases.append("粒度键含时间列")
        bases.append("写入方式=全量/分区覆写（每个周期重写一份）")
        if any(i in partition_ids for i in grain_time):
            bases.append("该时间列是表的分区列")
    elif write_families.get("merge", 0) > 0:
        kind = "object"
        bases.append("MERGE 更新（按主键合并，不留历史）")
        if not grain_time:
            bases.append("粒度键不含时间列")
    elif write_families.get("append", 0) > 0 and time_ids and not grain_time:
        kind = "event"
        bases.append("追加写入（不改历史）")
        bases.append("有时间列但不在粒度键里（像事件时间）")
    return {"kind": kind or "unknown", "bases": bases, "confirmed": len(bases) >= 2,
            "grain_time_ids": grain_time}


def raw_name(core: dict) -> str:
    """资产展示名：规则组英文名（制品包「规则组英文名称」），缺失回退目标表名。"""
    raw = core.get("raw") or {}
    return str(raw.get("rule_group_en") or "") or str((core.get("engine_ctx") or {})
                                                      .get("final_target_table") or "")


def load_pack(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save_pack(pack: dict, path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(pack, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


# ═══════════════════════════════════════════════════════════════
# 概要（模型每次都读）与字段清单/探查（按需读）
# ═══════════════════════════════════════════════════════════════

_SUMMARY_MAX_LINES = 300
_TRANSFORM_GROUPS = (("直取", ("direct",)), ("聚合/透视", ("aggregate", "pivot")),
                     ("窗口", ("window",)), ("条件/兜底/其它加工", ("case_when", "fallback", "expression")),
                     ("常量/变量", ("value",)), ("未知", ("unknown", "")))


def _names_of(pack: dict, ids) -> str:
    by = {f["id"]: f["name"] for f in pack["fields"]}
    return ", ".join(by.get(i, i) for i in (ids or []))


def _count_by(items, key):
    out = {}
    for it in items:
        out[key(it)] = out.get(key(it), 0) + 1
    return out


def render_summary(pack: dict, max_lines: int = _SUMMARY_MAX_LINES) -> str:
    """概要 markdown：事实在前（资产、列的构成、键与约束、关联与资格、取值映射），
    工具线索在后并标明「仅供参考」——判断由模型做。"""
    a, c, sk = pack["asset"], pack["constraints"], pack["skeleton"]
    fields = pack["fields"]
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
        L.append(f"- {r['step_id']} {r['join_type']}：{r['condition']}（{r['left']['table']} ↔ {r['right']['table']}；"
                 f"落到目标表的列：{_names_of(pack, r['carried_field_ids']) or '无'}）")
    for q in pack.get("qualifiers") or []:
        L.append(f"- {q['step_id']} 过滤条件：{'；'.join(q['predicates'])}")
    if not pack.get("relations") and not pack.get("qualifiers"):
        L.append("- 无")
    L.append("")
    L.append("## 取值映射（事实：CASE 的字面量对）")
    maps = [f for f in fields if f.get("case_pairs")]
    for f in maps[:40]:
        cp = f["case_pairs"]
        pairs = "，".join(f"{p['value']}→{p['label']}" for p in cp["pairs"])
        L.append(f"- {f['name']}（{f['id']}）：判断列 {cp['field']}；{pairs}" + (f"；否则→{cp['default']}" if cp["default"] else "")
                 + ("；【只认出部分分支，取值可能不全】" if cp["partial"] else ""))
    if not maps:
        L.append("- 没有 CASE 字面量对")
    wins = [f for f in fields if f.get("windows")]
    if wins:
        L.append("")
        L.append("## 窗口函数（事实）")
        for f in wins[:20]:
            for wd in f["windows"]:
                order = ", ".join(f"{c}{' DESC' if d else ''}" for c, d in zip(wd["order_by"], wd["order_desc"]))
                L.append(f"- {f['name']}（{f['id']}）：{wd['func']} OVER (PARTITION BY {', '.join(wd['partition_by']) or '—'}"
                         + (f" ORDER BY {order}" if order else "") + ")")
    L.append("")
    L.append("## 工具线索（仅供参考，可能不准——怎么归族、每列是什么角色、一行是什么，由你判断）")
    hint = sk.get("row_type_hint") or {}
    L.append(f"- 行类型线索：{hint.get('kind')}（依据：{'；'.join(hint.get('bases') or []) or '不足'}）")
    for cand in sk["identity_candidates"]:
        L.append(f"- 被键/分组/窗口点名的列 [{', '.join(cand['names'])}]：{'、'.join(cand['base_labels'])}"
                 f"（{'；'.join(cand['sources'])}）")
    rh = _count_by(fields, lambda f: f["role_hint"] or "无")
    L.append("- 列名形态线索：" + " · ".join(f"{_ROLE_HINT_LABEL.get(k, k)} {v}" for k, v in sorted(rh.items(), key=lambda kv: -kv[1])))
    L.append(f"- 族候选 {len(pack['families'])} 个（同源 / 同形 / 同名形态至少两条成立的聚在一起）：")
    for fam in pack["families"][:20]:
        fixed = "、".join(t.split(":", 1)[1] for t in fam["fixed_tokens"])
        axis = " × ".join(x["label"] for x in fam["axis"])
        L.append(f"  - {fam['id']}：{len(fam['member_ids'])} 列，{'+'.join(_BASIS_LABELS[b] for b in fam['basis'])}，"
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


def render_fields(fields: list, total: int = None, expressions: bool = False, limit: int = 400) -> str:
    """字段清单 markdown（一行一列的紧凑表；expressions=True 时每列附表达式）。"""
    total = len(fields) if total is None else total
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
            if f.get("case_pairs"):
                extra.append("CASE")
            if f.get("windows"):
                extra.append("窗口")
            if extra:
                src += "（" + "；".join(extra) + "）"
            L.append(f"| {f['id']} | {f['name']} | {f['comment']} | {f['type'] or '—'} | {f['transform_type']} | "
                     f"{src} | {keys} | {use} | {_ROLE_HINT_LABEL.get(f['role_hint'], f['role_hint']) or '—'} |")
        if len(fields) > limit:
            L.append(f"| … | 另有 {len(fields) - limit} 列未列出，请缩小筛选条件 | | | | | | | |")
    if expressions and fields[:limit]:
        L += ["", "## 表达式"]
        for f in fields[:limit]:
            steps = f"（{len(f['producing_steps'])} 个步骤写入）" if len(f.get("producing_steps") or []) > 1 else ""
            L.append(f"- {f['id']} {f['name']}{steps}：`{f['expression']}`")
    L.append("")
    return "\n".join(L)


def inspect_pack(pack: dict, family: str = "", field: str = "", search: str = "",
                 limit: int = 60) -> str:
    """按需探查：族候选成员 / 单列全部证据 / 关键字搜索。markdown。"""
    by_id = {f["id"]: f for f in pack["fields"]}
    if family:
        fam = next((f for f in pack["families"] if f["id"] == family), None)
        if not fam:
            return f"未找到族 {family}"
        lines = [f"# 族候选 {fam['id']}（{len(fam['member_ids'])} 列）——仅供参考",
                 f"- 依据：{'、'.join(_BASIS_LABELS[b] for b in fam['basis'])}｜来源表：{', '.join(fam['origin_tables']) or '常量'}",
                 f"- 固定词：{'、'.join(t.split(':', 1)[1] for t in fam['fixed_tokens']) or '无'}"
                 f"｜变化轴：{' × '.join(x['label'] for x in fam['axis']) or '—'}",
                 f"- 表达式模板：`{fam['example']}`", ""]
        lines.append(render_fields([by_id[i] for i in fam["member_ids"]], expressions=True))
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
                 f"- 列名线索（仅供参考）：{_ROLE_HINT_LABEL.get(f['role_hint'], f['role_hint']) or '无'}｜族候选：{', '.join(fam_ids) or '不在任何族里'}",
                 f"- CASE 字面量对：{json.dumps(f['case_pairs'], ensure_ascii=False) if f['case_pairs'] else '无'}",
                 f"- 窗口：{json.dumps(f['windows'], ensure_ascii=False) if f['windows'] else '无'}",
                 f"- 表达式：`{f['expression']}`"]
        for sid, expr in (f.get("expressions_by_step") or {}).items():
            if sid != steps[0]:
                lines.append(f"  - {sid} 的表达式：`{expr}`")
        de = (pack.get("data_evidence") or {}).get("fields", {}).get(f["id"])
        if de:
            lines.append(f"- 数据证据（画像/取值）：{json.dumps(de, ensure_ascii=False)}")
        return "\n".join(lines) + "\n"
    if search:
        hits = filter_fields(pack, search=search)
        return render_fields(hits, total=len(pack["fields"]), expressions=True, limit=limit)
    return render_summary(pack)
