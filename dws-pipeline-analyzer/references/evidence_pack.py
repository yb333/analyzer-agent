#!/usr/bin/env python3
"""evidence_pack —— 证据包（逆向技能交给本体技能的唯一契约，schema 0.2）。

定位：把装配核（pipeline_core.run_from_dir）已经算出的事实整理成一份自描述的 JSON，
交给 `dws-asset-ontology` 技能去出「资产说明书（语义视角）」。本模块只做装配与判定，
不碰 SQL/DDL 文本解析——结构提取一律走 engine 的纯 AST 函数。

包里是**事实**，不是判断：每列的来源、表达式、类型、约束、怎么被使用，以及定义性的逻辑
（CASE 规则、聚合口径、分组键、过滤条件、关联条件）。族候选、角色线索、行类型线索
只作参考，包里标明「仅供参考」。

六个维度与取数来源：
    命名  表名/表注释/字段名/中文名/别名/备注   knowledge.meta + catalog + target_fields_raw
    结构  类型/可空/主键/唯一/分区/分布键       engine_ctx.table_catalog
    定义  表达式/CASE 规则/聚合口径/窗口分区    field_mappings + engine.extract_*
    形态  写入方式/加载策略/调度周期/分区列     meta.load_strategy + meta.schedule
    约束  主键/唯一键/外键/非空/质量规则        catalog + dq_rules
    语境  分层/责任人/项目/上下游/关联          topology + data_flow + rules

包的顶层键（schema_version = "0.2"）：
    schema_version / generated_at / provenance    形态标记、生成时间、事实从哪来
    vocab                                         显示词表（角色线索/族依据/身份依据）
    asset                                         资产抬头：目标表、归属、步骤、写入、调度、分区
    fields[]                                      每个目标列一条：事实 + case_pairs + case_rules
                                                  + windows + aggregates + 线索
    families[] / skeleton                         族候选、身份候选、行类型线索（仅供参考）
    relations[] / constraints / qualifiers        关联、约束、过滤条件（含结构化原子）
    scopes[]                                      聚合范围：分组键 + 过滤原子 + HAVING 原子
    prior_understanding                           过程视角已形成的理解（假设，不是证据）

契约纪律：本包由逆向技能写、本体技能只读；本体的可变状态（数据检查记录）不放在包里。
改契约先升 schema_version，消费方按版本校验、不猜旧形态。

对外：
    build_pack(core, prior_understanding="", prior_source="")  → pack dict
    raw_name(core) / save_pack(pack, path)

Author: 院博
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from engine import (_normalize_table_name, _split_predicates,
                    extract_aggregates, extract_case_literal_pairs, extract_case_rules,
                    extract_equality_pairs, extract_group_keys, extract_predicate_atoms,
                    extract_window_partition, expression_signature)
from schedule_recovery import infer_schedule_type
from ts_export import _PK_NAME_HINTS, _dq_unique_columns, build_write_plan

PACK_SCHEMA_VERSION = "0.2"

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


def _bare(name: str) -> str:
    """列名 / 别名 → 查表键：小写、去空白、去引号。

    SQL 里的写法不统一：CUST_ID / "Cust_ID" / `cust_id` 都是同一列。凡是拿 SQL 文本里拆出来的
    名字去查表，都要先过这里——只小写不去引号的话，带引号的列名会静默查不到。
    """
    return _norm(name).strip('"`[]')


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

def build_pack(core: dict, prior_understanding: str = "",
              prior_source: str = "") -> dict:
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
            usage[_bare(u.get("field"))]["join"] += 1
            join_key_names.add(_bare(u.get("field")))
        for u in s.get("where_usage") or []:
            usage[_bare(u.get("field"))]["where"] += 1
        for u in s.get("groupby_usage") or []:
            usage[_bare(u.get("field"))]["group_by"] += 1

    scopes = _build_scopes(df_steps)
    cte_names = {sid: {c.get("name") for c in s.get("ctes") or []} for sid, s in df_steps.items()}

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
            "case_rules": None,
            "windows": windows,
            "aggregates": [],
            "signature": expression_signature(expr),
            "role_hint": "",
            "variable_like": "${" in expr,
            "constant_like": f.get("transform_type") == "value",
            "audit_like": False,
        }
        rec["type_kind"] = type_kind(rec["type"])
        rec["is_partition"] = name in {_bare(c) for c in (props.get("partition_columns") or [])}
        rec["role_hint"] = naming_role_hint(name, expr)
        rec["case_rules"] = extract_case_rules(expr) or None
        rec["aggregates"] = _aggregate_scope(lin, expr, f.get("producing_step"), cte_names)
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
        cols = tuple(sorted(c for c in (_bare(x) for x in uk) if c in by_name))
        if cols and cols != tuple(pk):
            identity[cols]["bases"].add("unique")
            identity[cols]["sources"].add("DDL 唯一键")
    for d in dq_rules:
        if not any(h in str(d.get("rule_name") or "") for h in _PK_NAME_HINTS):
            continue
        cols = _dq_unique_columns(str(d.get("sql") or ""))
        cols = tuple(sorted({_bare(c) for c in (cols or []) if _bare(c) in by_name}))
        if cols:
            identity[cols]["bases"].add("dq_unique")
            identity[cols]["sources"].add(f"质量规则 {d.get('rule_number')}")
    for sid in final_step_ids:
        step = topo_steps.get(sid, {})
        if str(step.get("delete_mode") or "") == "6":
            plan, _, _ = build_write_plan(step, str(df_steps[sid].get("raw_sql") or ""))
            # MERGE ON 两侧都是同名键（T.cust_id = T1.cust_id），落到目标表是同一列——去重
            cols = tuple(sorted({_bare(c.split(".")[-1])
                                 for c in (plan.get("condition_columns") or [])} & set(by_name)))
            if cols:
                identity[cols]["bases"].add("merge_on")
                identity[cols]["sources"].add("MERGE ON")
    for r in fields:
        for w in r["windows"]:
            cols = tuple(sorted({_bare(c) for c in w.get("partition_by") or [] if _bare(c) in by_name}))
            if cols:
                identity[cols]["bases"].add("window_partition")
                identity[cols]["sources"].add(f"窗口分区列（{r['name']}）")
    for sid in final_step_ids:
        gb = {_bare(u.get("field")) for u in df_steps[sid].get("groupby_usage") or []}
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
        # 别名在引擎里按原文保留（FROM ods.t A 的别名是 "A"），条件里却可能写 a——查表前归一
        alias_table = {_bare(j.get("alias")): _norm(j.get("source_table"))
                       for j in s.get("joins") or [] if j.get("alias")}
        for j in s.get("joins") or []:
            cond = j.get("join_condition") or ""
            if not cond:
                continue
            pairs = extract_equality_pairs(cond)
            for left, right in pairs:
                la, lf = left.rsplit(".", 1) if "." in left else ("", left)
                ra, rf = right.rsplit(".", 1) if "." in right else ("", right)
                la, lf, ra, rf = _bare(la), _bare(lf), _bare(ra), _bare(rf)
                relations.append({
                    "step_id": sid, "join_type": j.get("join_type"), "condition": cond,
                    "left": {"table": alias_table.get(la, la), "field": lf},
                    "right": {"table": alias_table.get(ra, ra), "field": rf},
                    # 落到目标表的字段（模型据此判断这条关联是否被资产携带）
                    "carried_field_ids": sorted({name_to_id[x] for x in (lf, rf)
                                                 if x in name_to_id}),
                    "other_conditions": _other_conditions(cond, pairs),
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
        where = df_steps[sid].get("where_clause") or ""
        preds = _split_predicates(where)
        if preds:
            qualifiers.append({"step_id": sid, "predicates": preds,
                               "atoms": extract_predicate_atoms(where)})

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
        # 词表随包走：消费方渲染时不用各抄一份（角色线索/族依据/身份依据的显示名）
        "vocab": {"role_hint": dict(_ROLE_HINT_LABEL), "family_basis": dict(_BASIS_LABELS),
                  "identity_base": dict(_IDENTITY_BASE_LABELS)},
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
        # 聚合范围：每个步骤主查询一条、每个 CTE 一条（fields[].aggregates[].scope_id 指到这里）
        "scopes": scopes,
        # 过程视角（/analyze 的 AI 增强）已经形成的理解——是假设，不是证据；没跑就没有
        "prior_understanding": ({"present": True, "source_file": prior_source,
                                 "text": prior_understanding}
                                if str(prior_understanding or "").strip()
                                else {"present": False, "source_file": "", "text": ""}),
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


def save_pack(pack: dict, path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(pack, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


# ═══════════════════════════════════════════════════════════════
# 定义性事实：聚合口径、聚合范围、关联里的非等值条件
# ═══════════════════════════════════════════════════════════════

def _build_scopes(df_steps: dict) -> list:
    """聚合范围：每个步骤的主查询一条、每个 CTE 一条——分组键、过滤条件原子、HAVING 原子。

    一个聚合的口径 = 函数 + 参数 + 所在范围的分组键 + 该范围过滤掉什么（时间窗口多半在过滤里）。
    主查询的分组键用引擎已落盘的 group_by；CTE 的分组键从 CTE 查询体原文取。
    """
    out = []
    for sid in sorted(df_steps):
        s = df_steps[sid]
        where = s.get("where_clause") or ""
        out.append({"id": sid, "step_id": sid, "cte": "",
                    "group_by": list(s.get("group_by") or []),
                    "filters": extract_predicate_atoms(where),
                    "having": extract_predicate_atoms(s.get("having_clause") or "")})
        for c in s.get("ctes") or []:
            out.append({"id": f"{sid}/cte/{c.get('name')}", "step_id": sid, "cte": c.get("name"),
                        "group_by": extract_group_keys(c.get("raw_sql") or ""),
                        "filters": extract_predicate_atoms(c.get("where_clause") or ""),
                        "having": []})
    return out


def _aggregate_scope(lin: dict, expr: str, step_id, cte_names: dict) -> list:
    """字段的聚合口径：聚合函数 + 它所在的范围（主查询还是哪个 CTE）。

    同一条表达式里重复出现的同一个聚合（透视列的 MAX(t.x) = 'P' … MAX(t.x) = 'C'）只记一次。
    """
    aggs, scope_id = extract_aggregates(expr), str(step_id)
    if not aggs:
        # 聚合发生在 CTE 里、主查询直取 CTE 的列（cte_expression 是 CTE 内的加工表达式）
        cte = str(lin.get("cte_name") or "")
        if cte and cte in (cte_names.get(step_id) or ()):
            aggs = extract_aggregates(str(lin.get("cte_expression") or ""))
            scope_id = f"{step_id}/cte/{cte}"
    seen, out = set(), []
    for a in aggs:
        key = (a["func"], a["distinct"], a["argument"], a["window"])
        if key not in seen:
            seen.add(key)
            out.append(dict(a, scope_id=scope_id))
    return out


def _other_conditions(cond: str, pairs: list) -> list:
    """关联条件里等值对之外的合取（不等、OR、带函数的条件）——原文保留，不让条件被悄悄丢掉。"""
    taken = {_norm(a) + "=" + _norm(b) for a, b in pairs}
    taken |= {_norm(b) + "=" + _norm(a) for a, b in pairs}
    out = []
    for p in _split_predicates(cond):
        key = re.sub(r"\s+", "", p).lower()
        if key in taken or key == "1=1":
            continue
        out.append(p)
    return out
