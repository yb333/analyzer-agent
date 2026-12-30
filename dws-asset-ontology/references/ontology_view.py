#!/usr/bin/env python3
"""ontology_view —— 读引擎的知识草稿，出语义档案（本体技能里「看」的这一侧）。

本体技能不解析 SQL。所有事实来自 /analyze 落盘的 {资产目录}/_internal/knowledge_draft.json——
引擎是单一真相；草稿里缺的确定性事实由引擎补，任务层不自己从原文补。

本模块做三件事，都只是选取、拼接、按名字做线索：
    选取  最终表的列、每个步骤的事实、所有范围的关联、DDL 声明的约束、质量规则
    组卷  把散落在草稿各处的事实拼到每一列上（类型注释、约束、加工类型、全链路标记、血缘、用法）
    线索  表达式模板相同的列、角色线索、身份候选、行类型线索——仅供参考，判断归模型

只读契约：知识草稿只读；本体自己的可变状态（数据检查记录）在工作目录的 data_evidence.json。

对外：
    load_dossier(asset_dir)                 → dossier（读草稿 + 组卷 + 线索；挂上数据证据）
    work_dir_of(asset_dir) / manual_path_of(asset_dir)
    render_dossier(dossier, max_lines)      → 概要 markdown（事实在前，线索在后）
    filter_columns(...) / render_columns(...) / inspect_dossier(...)

Author: 院博
"""

from __future__ import annotations

import json
import re
from pathlib import Path

DRAFT_RELPATH = Path("_internal") / "knowledge_draft.json"
WORK_DIRNAME = "ontology"
DATA_EVIDENCE_FILENAME = "data_evidence.json"
MANUAL_FILENAME = "asset_manual.json"      # 说明书只有 JSON（给模型、给对象级）和 HTML（从 JSON 渲染）
PRODUCER = "dws-pipeline-analyzer"   # 知识草稿的生产方
PRODUCER_COMMAND = ("python {" + PRODUCER + " 技能目录}/run.py analyze "
                    "--input {制品目录} --output ./output/")

# ── 命名形态词表（只是线索；角色由命名 × 类型 × 定义交叉来定）──
_TECHNICAL_NAMES = {"etl_time", "etl_date", "etl_cycle", "etl_batch", "batch_no", "batch_id",
                    "data_src", "data_source", "src_sys", "src_system", "del_flag", "is_delete",
                    "crt_cycle_id", "last_upd_cycle_id", "dw_last_update_date", "load_time",
                    "upd_time", "update_time", "create_time", "created_by", "updated_by"}
_TECHNICAL_PREFIXES = ("etl_", "dw_")
_MEASURE_WORDS = {"amt", "amount", "bal", "balance", "cnt", "count", "qty", "sum", "tot", "total",
                  "avg", "rate", "ratio", "pct", "score", "fee", "price", "txn", "num_cnt", "value", "val"}
_WINDOW_TOKENS = {"cur", "m1", "m2", "m3", "m6", "m12", "ytd", "mtd", "d1", "w1", "q1", "h1",
                  "prev", "last", "ly", "lm", "ld"}
_TIME_SUFFIXES = {"date", "time", "dt", "day", "mon", "month", "yr", "year", "cycle", "ts", "timestamp"}

_ROLE_HINT_LABEL = {"identity": "标识", "measure": "度量", "category": "分类", "flag": "标志",
                    "time": "时间", "descriptive": "描述", "technical": "技术", "": ""}
SHAPE_LABELS = {"all_null": "恒空", "constant": "常量", "enum": "枚举", "id": "标识", "text": "文本",
                "measure": "度量", "time": "时间", "other": "其他", "": "未知"}   # 与 ontology_checks.SHAPE_LABELS 同词表


def _fmt_n(v) -> str:
    return "—" if v is None else (str(int(v)) if isinstance(v, float) and v.is_integer() else str(v))
_IDENTITY_BASE_LABELS = {"pk": "DDL 主键", "unique": "DDL 唯一键", "group_by": "GROUP BY 分组列"}

# ── 字段的角色：每列一个，工具按线索给初始值，模型改 ──
#   粒度不设角色：哪几列在粒度键里，由说明书的 row.grain_fields 声明
ROLES = ("relation", "dimension", "label", "measure", "attribute", "audit")
ROLE_LABELS = {"relation": "关系", "dimension": "维度", "label": "标签", "measure": "度量",
               "attribute": "属性", "audit": "审计"}
ROLE_DOC = {"relation": "指向谁：值是另一个对象的标识——出现在关联条件里、名字像 xxx_id",
            "dimension": "属于哪一类：取值有限、有码表，用来分组筛选（时间列也算）",
            "label": "加工规则打上的判定结果：名字像 is_/flag_/ind，值是 Y/N、0/1 这类——不管是谁加工的，带过来也算",
            "measure": "可以加总的数：聚合 / 透视 / 窗口加工出来的，或名字像金额数量",
            "attribute": "主体自身的描述内容：名称、地址、日期、备注——不是指向谁、不是分类、不是多少",
            "audit": "加工过程留下的技术字段：常量 / 批次变量、列名像审计列"}
ROLE_ORDER = {"relation": 0, "dimension": 1, "label": 2, "measure": 3, "attribute": 4, "audit": 5}   # 阅读顺序：先键和关系
_ROLE_ALIASES = {v: k for k, v in ROLE_LABELS.items()}


def normalize_role(value) -> str:
    """角色的写法归一：中英文都认，认不出来的原样留着（按属性探索）。"""
    v = str(value or "").strip().lower()
    return _ROLE_ALIASES.get(v, v)


def initial_role(f: dict, sk: dict, top_ids: set) -> tuple:
    """一列的初始角色和它的线索（都是草稿里的事实，不是判断）。"""
    fid, hint = f["id"], f.get("role_hint") or ""
    if fid in set(sk.get("technical_field_ids") or []):
        return "audit", "常量/变量列，列名像审计列"
    if hint == "technical":
        return "audit", "列名像审计列"
    if hint == "flag":
        return "label", "列名像标志（is_/has_/flag_/ind）"
    if fid in set(sk.get("measure_field_ids") or []) and f.get("type_kind") == "number":
        # MAX(名称) 这种"取一个值"的聚合不是度量：聚合出来还得是数值才算
        return "measure", ("聚合/透视/窗口加工出来的数" if f.get("transform_type") in ("aggregate", "pivot", "window")
                           else "数值列，列名像度量")
    if fid in top_ids:
        if f.get("type_kind") in ("date", "datetime"):
            return "dimension", "候选粒度键里的时间列"
        return "relation", "候选粒度键里的标识列（指向这张表的主语）"
    if fid in set(sk.get("reference_field_ids") or []):
        return "relation", "出现在加工的关联条件里"
    if hint == "identity":
        return "relation", "列名以 id/no/code 结尾"
    if hint in ("category", "time"):
        return "dimension", ("列名像分类" if hint == "category" else "日期时间列")
    if hint == "measure":
        return "measure", "列名像度量"
    return "attribute", "其余的列"


# 同干：名字去掉时间窗 token、再去掉尾部的"侧面"后缀（id/name/type/lvl…）后相同——cust_type_code 和 cust_type_name 同干
_SIDE_TOKENS = {"id", "no", "code", "cd", "key", "uid", "gid", "name", "nm", "shrtname", "desc", "type", "typ", "lvl",
                "level", "status", "stat", "cls", "class", "flag", "ind"}


def name_stem(name: str) -> str:
    toks = [t for t in _tokens(name) if t not in _WINDOW_TOKENS]
    while len(toks) > 1 and toks[-1] in _SIDE_TOKENS:
        toks.pop()
    return "_".join(toks)


def same_stem_clusters(fields: list) -> list:
    """名字同干的簇（2 到 12 列）：骨架只预填这一种族，其余由模型归。带时间窗的列（各指标 × 各口径）不参与。"""
    by = {}
    for f in fields:
        if any(t in _WINDOW_TOKENS for t in _tokens(f["name"])):
            continue
        by.setdefault(f.get("stem") or name_stem(f["name"]), []).append(f)
    return [v for _, v in sorted(by.items(), key=lambda kv: min(x["id"] for x in kv[1])) if 2 <= len(v) <= 12]


def sort_by_role(fields: list) -> list:
    """阅读顺序：角色（关系 → 维度 → 标签 → 度量 → 属性 → 审计）→ 同干 → 编号。不按列的先后。"""
    return sorted(fields, key=lambda f: (ROLE_ORDER.get(f.get("role") or "", 9), f.get("stem") or "", f["id"]))


def role_lines(dossier: dict) -> list:
    """概要里「角色」那几行：每种角色有哪些列、线索是什么。"""
    fields = dossier["fields"]
    by = {}
    for f in fields:
        by.setdefault(f.get("role") or "", []).append(f)
    L = []
    for r in ROLES:
        if by.get(r):
            L.append(f"- {ROLE_LABELS[r]} {len(by[r])}（{ROLE_DOC[r]}）：" + ", ".join(f["name"] for f in by[r][:40])
                     + (" …" if len(by[r]) > 40 else ""))
    return L
LINEAGE_LABELS = {"pass_through": "全链路直取", "derived": "有加工", "constant": "常量/变量",
                  "unknown": "未找到"}

_SUMMARY_MAX_LINES = 300
_TRANSFORM_GROUPS = (("直取", ("direct",)), ("聚合/透视", ("aggregate", "pivot")),
                     ("窗口", ("window",)), ("条件/兜底/其它加工", ("case_when", "fallback", "expression")),
                     ("常量/变量", ("value",)), ("未知", ("unknown", "")))


class DraftError(ValueError):
    """知识草稿缺失或不合形。调用方打印后 exit 2。"""


# ═══════════════════════════════════════════════════════════════
# 小工具
# ═══════════════════════════════════════════════════════════════

def _norm(name: str) -> str:
    return str(name or "").strip().lower()


def _bare(name: str) -> str:
    """列名 → 键：小写、去空白、去引号。"""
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


def naming_role_hint(name: str) -> str:
    """列名形态 → 角色线索（identity/measure/category/flag/time/descriptive/technical/''）。

    先剥掉时间窗 token 再看前后缀：dep_bal_cur → [dep, bal] → 度量；is_hold_dep_12m → 标志。
    """
    low = _norm(name)
    toks = [t for t in _tokens(name) if t not in _WINDOW_TOKENS]
    if not toks:
        return ""
    if low in _TECHNICAL_NAMES or low.startswith(_TECHNICAL_PREFIXES):
        return "technical"
    if toks[0] in ("is", "has") or low.startswith(("is_", "has_", "flag_")) \
            or toks[-1] in {"flag", "ind", "indicator"}:
        return "flag"
    if toks[-1] in _TIME_SUFFIXES:
        return "time"
    if toks[-1] in {"id", "no", "key", "sn", "seq", "num"}:
        return "identity"
    if toks[-1] in {"type", "lvl", "level", "cls", "class", "cat", "category", "status", "stat",
                    "grade", "src", "source", "scope", "kind", "mode", "channel", "code", "cd"}:
        return "category"                     # xxx_code 多是分类编码（维度），不是指向谁的标识
    if toks[-1] in _MEASURE_WORDS:
        return "measure"
    if toks[-1] in {"name", "desc", "memo", "remark", "title", "addr", "address", "text", "label",
                    "comment"}:
        return "descriptive"
    # 后缀认不出时看词干里有没有度量词
    if any(t in _MEASURE_WORDS for t in toks[1:]):
        return "measure"
    return ""


def _count_by(items, key):
    out = {}
    for it in items:
        out[key(it)] = out.get(key(it), 0) + 1
    return out


def _names_of(dossier: dict, ids) -> str:
    by = {f["id"]: f["name"] for f in dossier["fields"]}
    return ", ".join(by.get(i, i) for i in (ids or []))


def _expression(f: dict) -> str:
    """一列的表达式原文（以首个产出步骤为准）。"""
    return (f.get("expressions_by_step") or {}).get(f.get("producing_step"), "")


# ═══════════════════════════════════════════════════════════════
# 定位与加载（只读契约）
# ═══════════════════════════════════════════════════════════════

def resolve_asset_dir(path) -> Path:
    """--asset-dir → 资产目录（/analyze 的输出子目录：交付物在根，过程件在 _internal/）。"""
    p = Path(str(path or "").strip()).expanduser()
    if not p.is_dir():
        raise DraftError(f"资产目录不存在：{p}")
    return p


def draft_path(asset_dir) -> Path:
    return Path(asset_dir) / DRAFT_RELPATH


def work_dir_of(asset_dir) -> Path:
    """本体技能的工作目录：说明书的结构化内容、检查记录、报告都写在这里。"""
    return Path(asset_dir) / "_internal" / WORK_DIRNAME


def manual_path_of(asset_dir) -> Path:
    """说明书（JSON）：与过程视角的 asset_report.html 同级；HTML 视图同名。"""
    return Path(asset_dir) / MANUAL_FILENAME


LEDGER_FILENAME = "profile_ledger.json"    # 画像的账：跳过的语句（带原因）、标为"不是问题"的意外（带原因）
TARGET_FILENAME = "profile_target.json"    # 画像对象（--table 指定过就记在这里；不指定 = 资产自己）


def data_evidence_path(work_dir) -> Path:
    return Path(work_dir) / DATA_EVIDENCE_FILENAME


def load_data_evidence(work_dir) -> dict:
    """数据证据 side-car（没有就是空账本）。"""
    p = data_evidence_path(work_dir)
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"checks": [], "profile": None, "rows": None, "fields": {}, "facts": {}, "raw": {}, "statements": {}, "errors": [],
            "surprises": []}


def save_data_evidence(dossier: dict, work_dir) -> Path:
    """判完主张只回写 side-car——知识草稿永不写。"""
    p = data_evidence_path(work_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(dossier.get("data_evidence") or {}, ensure_ascii=False, indent=2),
                 encoding="utf-8")
    return p


def load_dossier(asset_dir, with_data: bool = True) -> dict:
    """读知识草稿 → 组卷 → 线索。草稿缺失或不合形是参数错误（exit 2）。"""
    asset_dir = resolve_asset_dir(asset_dir)
    p = draft_path(asset_dir)
    if not p.exists():
        raise DraftError(
            f"{asset_dir} 下没有知识草稿（{DRAFT_RELPATH}）——先用逆向技能 {PRODUCER} 跑 analyze：\n"
            f"  {PRODUCER_COMMAND}\n"
            f"  再把它打印的「输出目录」作为 --asset-dir")
    try:
        draft = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise DraftError(f"知识草稿 {p} 不是合法 JSON：{e}") from e
    if not isinstance(draft, dict) or "field_mappings" not in draft or "data_flow" not in draft:
        raise DraftError(f"{p} 不像知识草稿（缺 field_mappings / data_flow）——请用 {PRODUCER} 重新 analyze")
    d = build_dossier(draft, asset_name=asset_dir.name)
    if with_data:
        d["data_evidence"] = load_data_evidence(work_dir_of(asset_dir))
    script = work_dir_of(asset_dir) / "profile_script.json"          # 当前的画像脚本（语句、编号、指纹）
    if script.exists():
        try:
            d["profile_script"] = json.loads(script.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            d["profile_script"] = None
    asks = work_dir_of(asset_dir) / "asks.json"                       # 模型问到过的（--stage ask）：第二档的出题请求
    if asks.exists():
        try:
            d["asks"] = json.loads(asks.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            d["asks"] = []
    d["profile_ledger"] = _read_side(work_dir_of(asset_dir) / LEDGER_FILENAME, {"skipped": {}, "dismissed": {}})
    target = _read_side(work_dir_of(asset_dir) / TARGET_FILENAME, {})
    if target.get("table"):                                             # 画像对象被 --table 指定过：以它为准
        d["asset"]["target_full"] = target["table"]
        d["asset"]["target_table"] = str(target["table"]).split(".")[-1]
        d["asset"]["target_given"] = True
    return d


def _base_tables(steps: list, meta: dict) -> set:
    """底表：链路最后一步的来源表 + 视图信息里记的底表（资产是 _i 视图时）。"""
    info = meta.get("asset_info") or {}
    out = {t for s in steps if s.get("writes_final") for t in (s.get("source_tables") or []) if t}
    if info.get("base_table"):
        out.add(f"{info['base_schema']}.{info['base_table']}" if info.get("base_schema") else str(info["base_table"]))
    return out


def _read_side(p: Path, default: dict) -> dict:
    if not p.exists():
        return json.loads(json.dumps(default))
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return json.loads(json.dumps(default))
    data = data if isinstance(data, dict) else {}
    return {**json.loads(json.dumps(default)), **data}


def save_side(asset_dir, name: str, data: dict) -> Path:
    p = work_dir_of(asset_dir) / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


# ═══════════════════════════════════════════════════════════════
# 组卷：选取 + 拼接
# ═══════════════════════════════════════════════════════════════

def build_dossier(draft: dict, asset_name: str = "") -> dict:
    """知识草稿 → 语义档案。每一条都是草稿里事实的选取与拼接，不含推导。"""
    meta = draft.get("meta") or {}
    topo_steps = draft.get("topology", {}).get("steps") or []
    df_steps = draft.get("data_flow", {}).get("steps") or []
    tables = draft.get("data_flow", {}).get("tables") or []
    all_fields = draft.get("field_mappings", {}).get("fields") or []
    source = draft.get("source") or {}
    descriptions = {d.get("step_id"): d for d in
                    (draft.get("business_logic", {}).get("step_descriptions") or [])}

    target_name = _norm(meta.get("target_table"))
    final_steps = [s for s in topo_steps
                   if _norm(s.get("target_table_full", "")).split(".")[-1] == target_name]
    final_ids = [s.get("step_id") for s in final_steps]
    final_rule_codes = {s.get("rule_code") for s in final_steps}
    target_full = final_steps[0].get("target_table_full") if final_steps else meta.get("target_table", "")
    target_table = next((t for t in tables
                         if _norm(f"{t.get('schema', '')}.{t.get('name', '')}") == _norm(target_full)), {})
    target_ddl = target_table.get("ddl") or {}
    ddl_fields = target_ddl.get("fields") or {}

    # 制品包 TargetFields 的加密/别名/备注（只对最终表的规则）
    tf_raw = {_bare(tf.get("target_field")): tf for tf in (source.get("target_fields_raw") or [])
              if tf.get("rule_code") in final_rule_codes}

    # 字段使用次数（按列名，全部步骤）
    usage, join_key_names = {}, set()
    for s in df_steps:
        for kind, key in (("join", "join_usage"), ("where", "where_usage"), ("group_by", "groupby_usage")):
            for u in s.get(key) or []:
                name = _bare(u.get("field"))
                if not name:
                    continue
                usage.setdefault(name, {"join": 0, "where": 0, "group_by": 0})[kind] += 1
                if kind == "join":
                    join_key_names.add(name)

    # ── 步骤事实 ──
    steps, relations = [], []
    for s in df_steps:
        sid = s.get("step_id")
        topo = next((t for t in topo_steps if t.get("step_id") == sid), {})
        desc = descriptions.get(sid) or {}
        steps.append({
            "step_id": sid, "rule_code": s.get("rule_code") or topo.get("rule_code"),
            "rule_name": topo.get("rule_name", ""), "exec_sequence": topo.get("exec_sequence"),
            "target_table": s.get("target_table", ""),
            "target_table_full": topo.get("target_table_full", ""),
            "writes_final": sid in final_ids,
            "is_view_step": bool(topo.get("is_view_step")),
            "source_tables": [str(x) for x in (topo.get("source_tables_from_sql") or [])],
            "write_mode": s.get("write_mode", ""),
            "delete_mode": topo.get("delete_mode", ""), "delete_mode_label": topo.get("delete_mode_label", ""),
            "delete_condition": topo.get("delete_condition", ""),
            "where_clause": s.get("where_clause", ""), "group_by": list(s.get("group_by") or []),
            "raw_sql": s.get("raw_sql", ""),        # 该步 SQL 原文（MERGE ON 之类由模型读，本技能不解析）
            "having_clause": s.get("having_clause", ""),
            "structured_summary": s.get("structured_summary", ""),
            "purpose": desc.get("purpose", ""), "logic": desc.get("logic", ""),
            "ctes": [{"name": c.get("name", ""), "raw_sql": c.get("raw_sql", ""),
                      "where_clause": c.get("where_clause", "")} for c in s.get("ctes") or []],
        })
        relations.extend({"step_id": sid, **r} for r in s.get("relations") or [])
    steps.sort(key=lambda x: (x["exec_sequence"] is None, x["exec_sequence"] or 0, x["step_id"]))

    # ── 最终表的列（多个步骤写同一张目标表时同名列只留一条，各步表达式留档）──
    by_name = {}
    for f in all_fields:
        if f.get("producing_step") not in final_ids:
            continue
        name = _norm(f.get("target_field"))
        if not name:
            continue
        sources = f.get("physical_source") or []
        if name in by_name:
            rec = by_name[name]
            rec["producing_steps"].append(f.get("producing_step"))
            hops = f.get("lineage") or []
            rec["expressions_by_step"][f.get("producing_step")] = hops[0].get("raw_sql", "") if hops else ""
            continue
        lineage = f.get("lineage") or []
        ddl = ddl_fields.get(name) or {}
        tf = tf_raw.get(name) or {}
        hops = lineage
        rec = {
            "id": "",  # 稍后统一编号
            "name": name,
            "comment": str(f.get("field_comment") or ddl.get("comment") or tf.get("remark") or ""),
            "type": str(f.get("field_type") or ddl.get("type") or tf.get("field_type") or ""),
            "type_kind": "",
            "nullable": ddl.get("nullable"),
            "is_pk": bool(ddl.get("is_pk")),
            "is_unique": bool(ddl.get("is_unique")),
            "is_partition": name in {_bare(c) for c in target_ddl.get("partition_columns") or []},
            "is_distribute": bool(ddl.get("is_distribute_key")),
            "encryption": str(tf.get("encryption") or ""),
            "alias": str(tf.get("alias") or ""),
            "remark": str(tf.get("remark") or ""),
            "in_target_fields": bool(f.get("in_target_fields")),
            "producing_step": f.get("producing_step"),
            "producing_steps": [f.get("producing_step")],
            "expressions_by_step": {f.get("producing_step"): hops[0].get("raw_sql", "") if hops else ""},
            "transform_type": str(f.get("transform_type") or ""),
            "lineage_kind": str(f.get("lineage_kind") or "unknown"),
            "defined_at": str(f.get("defined_at") or ""),
            "signature": str(f.get("signature") or ""),
            "lineage": lineage,
            "physical_sources": [{"table": _norm(p.get("table")), "field": _norm(p.get("field")),
                                  "step_id": p.get("step_id", ""), "transform": p.get("transform", "")}
                                 for p in sources],
            "origin_tables": sorted({_norm(p.get("table")) for p in sources if p.get("table")}),
            "usage": dict(usage.get(name, {"join": 0, "where": 0, "group_by": 0})),
            "role_hint": naming_role_hint(name),
            "constant_like": f.get("transform_type") == "value",
            "variable_like": "${" in (hops[0].get("raw_sql", "") if hops else ""),
        }
        rec["type_kind"] = type_kind(rec["type"])
        by_name[name] = rec
    fields = list(by_name.values())
    for i, rec in enumerate(fields, 1):
        rec["id"] = _field_id(i)

    # ── 约束 ──
    pk = sorted(_bare(n) for n, d in ddl_fields.items() if d.get("is_pk"))
    constraints = {
        "pk": pk,
        "unique_keys": [[_bare(x) for x in uk] for uk in (target_ddl.get("unique_keys") or [])],
        "foreign_keys": list(target_ddl.get("foreign_keys") or []),
        "not_null": sorted(r["name"] for r in fields if r["nullable"] is False),
        "dq": [{k: str(d.get(k) or "") for k in ("rule_number", "rule_name", "rule_desc", "check_type",
                                                 "alert_level", "sql")}
               for d in (meta.get("dq_rules") or [])],
        "dq_present": bool(meta.get("dq_rules")),
        "ddl_present": bool(ddl_fields),
        "quality_issues": [{"severity": i.get("severity", ""), "title": i.get("title", ""),
                            "step_id": i.get("step_id", "")}
                           for i in (draft.get("quality", {}).get("issues") or [])],
    }

    # ── 资产抬头 ──
    rule0 = next((r for r in (source.get("rule_sheet_raw") or []) if r), {})
    ls = meta.get("load_strategy") or {}
    write_families = _count_by(final_steps, lambda s: {"6": "merge", "2": "append"}.get(
        str(s.get("delete_mode") or ""),
        "full" if str(s.get("delete_mode") or "") in ("1", "3", "4", "5") else "unknown"))
    f_tasks = (meta.get("schedule") or {}).get("f_tasks") or []
    asset = {
        "name": asset_name or meta.get("target_table", ""),
        "target_schema": target_full.split(".")[0] if "." in target_full else "",
        "target_table": target_full.split(".")[-1],
        "target_full": target_full,
        "table_comment": str(meta.get("table_comment") or ""),
        "layer": target_table.get("layer", ""),
        "project_code": str(rule0.get("project_code") or ""),
        "business_owner": str(rule0.get("business_owner") or ""),
        "data_source": str(rule0.get("data_source") or ""),
        "write": {"strategy": ls.get("strategy", ""), "label": ls.get("label", ""),
                  "detail": ls.get("detail", ""), "families": dict(write_families)},
        "schedule": ({"cron": str(f_tasks[0].get("schedule_cron") or ""),
                      "task_name": str(f_tasks[0].get("task_name") or "")} if f_tasks else None),
        "partition": {"method": target_ddl.get("partition_method", ""),
                      "columns": [_bare(c) for c in (target_ddl.get("partition_columns") or [])]},
        "distribute_columns": [_bare(c) for c in (target_ddl.get("distribute_columns") or [])],
        "unique_keys": constraints["unique_keys"],
        "foreign_keys": constraints["foreign_keys"],
        "steps": steps,
        # 画像对象：资产自己。资产是 _i 视图时链路最后一步就是视图（is_view_step / meta.asset_info）；底表（_f）只是事实
        "is_view": bool(meta.get("asset_info", {}).get("is_view")) or any(s.get("is_view_step") for s in steps if s.get("writes_final")),
        "base_tables": sorted(_base_tables(steps, meta)),
    }

    dossier = {
        "schema_version": "dossier/1",
        "provenance": {"dialect": meta.get("dialect", ""), "source_file": meta.get("source_file", ""),
                       "rule_group_code": meta.get("rule_group_code", ""),
                       "analysis_time": meta.get("analysis_time", ""), "version": meta.get("version", "")},
        "asset": asset,
        "fields": fields,
        "relations": relations,
        "constraints": constraints,
        "templates": [],
        "skeleton": {},
    }
    dossier["templates"] = _build_templates(fields)
    dossier["skeleton"] = _build_skeleton(dossier, join_key_names)
    cands = dossier["skeleton"]["identity_candidates"]
    top_ids = set(cands[0]["ids"]) if cands else set()
    for f in fields:                                  # 每列的初始角色和同干：都是事实，模型会改
        f["role"], f["role_basis"] = initial_role(f, dossier["skeleton"], top_ids)
        f["stem"] = name_stem(f["name"])
    return dossier


def _field_id(n: int) -> str:
    return f"F{n:03d}"


# ═══════════════════════════════════════════════════════════════
# 线索（仅供参考）
# ═══════════════════════════════════════════════════════════════

_TRIVIAL_SIGNATURES = {"", "col", "lit_s", "lit_n", "null", "bool", "star", "id"}
_TRIVIAL_WRAP_RE = re.compile(r"^[a-z_0-9]+\(col\)$")      # max(col) 这种单列外包一层函数


def _build_templates(fields: list) -> list:
    """表达式模板相同的列：引擎给的签名（列名与字面量占位后的结构）一样、来自同一批表的列。

    这只是一条事实，不是族——族怎么归由模型判断。单列直取、单列外包一个函数这类谁都一样的
    模板不列；也不拿"来自同一张表"当理由把列凑在一起（来源只说明列从哪来，不说明它们是一类）。
    """
    groups = {}
    for r in fields:
        sig = r.get("signature") or ""
        if sig in _TRIVIAL_SIGNATURES or _TRIVIAL_WRAP_RE.match(sig):
            continue
        groups.setdefault((tuple(r["origin_tables"]), sig), []).append(r)
    templates = []
    for (origin_tables, sig), members in groups.items():
        if len(members) < 2:
            continue
        ms = sorted(members, key=lambda m: m["id"])
        templates.append({
            "origin_tables": list(origin_tables), "signature": sig,
            "member_ids": [m["id"] for m in ms], "member_names": [m["name"] for m in ms],
            "example_member": ms[0]["name"], "example": _expression(ms[0]),
        })
    templates.sort(key=lambda x: (-len(x["member_ids"]), x["member_names"][0]))
    for i, t in enumerate(templates, 1):
        t["id"] = f"T{i:02d}"
    return templates


def _build_skeleton(dossier: dict, join_key_names: set) -> dict:
    """身份候选、各类列清单、行类型线索。"""
    fields, c = dossier["fields"], dossier["constraints"]
    by_name = {r["name"]: r for r in fields}
    identity = {}

    def add(cols, base, source):
        cols = tuple(sorted({x for x in cols if x in by_name}))
        if cols:
            identity.setdefault(cols, {"bases": set(), "sources": set()})
            identity[cols]["bases"].add(base)
            identity[cols]["sources"].add(source)

    add(c["pk"], "pk", "DDL 主键")
    for uk in c["unique_keys"]:
        add(uk, "unique", "DDL 唯一键")
    for s in dossier["asset"]["steps"]:
        if s["writes_final"]:
            # 分组键按原文记（t.cust_id）：取列名部分
            add({_bare(g.split(".")[-1]) for g in s["group_by"]}, "group_by", f"{s['step_id']} GROUP BY")
    keys = list(identity)
    # 候选里存在真子集的，超集不是粒度（GROUP BY 里跟着带出的函数依赖属性不构成身份）
    pruned = [k for k in keys if not any(set(o) < set(k) for o in keys)]
    name_to_id = {r["name"]: r["id"] for r in fields}

    def _rank(k):
        return (-len(identity[k]["bases"]), 0 if "pk" in identity[k]["bases"] else 1,
                min(int(name_to_id[x][1:]) for x in k))

    candidates = [{"names": list(k), "ids": [name_to_id[x] for x in k],
                   "bases": sorted(identity[k]["bases"]),
                   "base_labels": [_IDENTITY_BASE_LABELS.get(b, b) for b in sorted(identity[k]["bases"])],
                   "sources": sorted(identity[k]["sources"]),
                   "confirmed": len(identity[k]["bases"]) >= 2} for k in sorted(pruned, key=_rank)]

    time_ids = [r["id"] for r in fields
                if r["type_kind"] in ("date", "datetime") or r["role_hint"] == "time" or r["is_partition"]]
    partition_ids = [r["id"] for r in fields if r["is_partition"]]
    measure_ids = [r["id"] for r in fields
                   if r["transform_type"] in ("aggregate", "pivot", "window")
                   or (r["type_kind"] == "number" and r["role_hint"] == "measure")]
    reference_ids = [r["id"] for r in fields if r["name"] in join_key_names]
    # 批次变量/常量列：列名像审计列，或值纯粹是批次变量而类型又不是日期——算技术列候选
    technical_ids = [r["id"] for r in fields if r["constant_like"] and (
        r["role_hint"] == "technical"
        or (r["variable_like"] and r["type_kind"] not in ("date", "datetime")))]

    top = candidates[0]["ids"] if candidates else []
    grain_time = [i for i in top if i in time_ids]
    fam = dossier["asset"]["write"]["families"]
    bases, kind = [], ""
    if grain_time and fam.get("full", 0) > 0:
        kind = "observation"
        bases += ["粒度键含时间列", "写入方式=全量/分区覆写（每个周期重写一份）"]
        if any(i in partition_ids for i in grain_time):
            bases.append("该时间列是表的分区列")
    elif fam.get("merge", 0) > 0:
        kind = "object"
        bases.append("MERGE 更新（按主键合并，不留历史）")
        if not grain_time:
            bases.append("粒度键不含时间列")
    elif fam.get("append", 0) > 0 and time_ids and not grain_time:
        kind = "event"
        bases += ["追加写入（不改历史）", "有时间列但不在粒度键里（像事件时间）"]
    return {
        "identity_candidates": candidates,
        # 称主键/唯一的质量规则：原文给模型读（哪几列由模型判断，本技能不解析 SQL）
        "dq_unique_rules": [d for d in c["dq"] if any(h in d["rule_name"] for h in ("主键", "唯一"))],
        "merge_steps": [s["step_id"] for s in dossier["asset"]["steps"]
                        if s["writes_final"] and str(s.get("delete_mode")) == "6"],
        "time_field_ids": time_ids, "partition_field_ids": partition_ids,
        "measure_field_ids": measure_ids, "reference_field_ids": reference_ids,
        "technical_field_ids": technical_ids,
        "row_type_hint": {"kind": kind or "unknown", "bases": bases, "confirmed": len(bases) >= 2,
                          "grain_time_ids": grain_time},
    }


# ═══════════════════════════════════════════════════════════════
# 概要（模型每次都读）
# ═══════════════════════════════════════════════════════════════

def _side_text(side: dict) -> str:
    if not side:
        return "—"
    return f"{side.get('table') or '(' + '别名 ' + side.get('alias', '') + ')'}.{side.get('column', '')}"


def relation_text(r: dict) -> str:
    if not r.get("left"):
        text = f"[{r.get('scope', '')}] {r.get('join_type', '')}：{r.get('condition', '')}"
    else:
        text = (f"[{r.get('scope', '')}] {r.get('join_type', '')}："
                f"{_side_text(r.get('left'))} = {_side_text(r.get('right'))}")
    if r.get("other_conditions"):
        text += f"（其他条件：{'；'.join(r['other_conditions'])}）"
    return text


def render_dossier(dossier: dict, max_lines: int = _SUMMARY_MAX_LINES) -> str:
    """概要 markdown：事实在前（资产、步骤与取数事实、列的构成、键与约束、关联），线索在后。"""
    a, c, sk = dossier["asset"], dossier["constraints"], dossier["skeleton"]
    fields, steps, relations = dossier["fields"], dossier["asset"]["steps"], dossier["relations"]
    L = [f"# 语义证据概要：{a['name']}", "", "## 资产（事实）"]
    L.append(f"- 目标表：`{a['target_full']}`" + (f"（{a['table_comment']}）" if a["table_comment"] else ""))
    L.append(f"- 归属：项目 {a['project_code'] or '未知'} / 业务责任人 {a['business_owner'] or '未知'} / "
             f"分层 {a['layer'] or '未知'} / 数据源 {a['data_source'] or '未知'}")
    w = a["write"]
    L.append(f"- 写入形态：{w['label'] or '未知'}（{w['detail'] or '—'}）")
    if a.get("schedule"):
        L.append(f"- 调度：cron `{a['schedule']['cron']}`，任务 {a['schedule']['task_name']}")
    else:
        L.append("- 调度：知识草稿里没有 LTS 调度信息")
    L.append(f"- 分区：{(a['partition']['method'] + ' ') if a['partition']['method'] else ''}"
             f"{', '.join(a['partition']['columns']) or '无/未知'}｜分布键：{', '.join(a['distribute_columns']) or '无/未知'}")
    L.append(f"- 证据完备度：DDL {'有' if c['ddl_present'] else '无'} / DQ {'有' if c['dq_present'] else '无'} / "
             f"步骤 {len(steps)} 个 / 目标表 {len(fields)} 列")
    L.append("")
    L.append("## 步骤与取数事实")
    for s in steps:
        head = f"- {s['step_id']} → {s['target_table_full'] or s['target_table']}"
        head += "（目标表）" if s["writes_final"] else "（中间表）"
        head += f"｜{s['delete_mode_label'] or s['write_mode']}"
        if s.get("delete_condition"):
            head += f"，条件 {s['delete_condition']}"
        L.append(head)
        if s.get("structured_summary"):
            L.append(f"  - 摘要：{s['structured_summary']}")
        detail = []
        if s.get("where_clause"):
            detail.append(f"过滤：{s['where_clause']}")
        if s.get("group_by"):
            detail.append("分组：" + "、".join(s["group_by"]))
        if s.get("having_clause"):
            detail.append(f"HAVING：{s['having_clause']}")
        if detail:
            L.append("  - " + "｜".join(detail))
        if s.get("ctes"):
            L.append("  - CTE：" + "、".join(x["name"] for x in s["ctes"]))
    L.append("")
    L.append("## 列的构成（事实）")
    lg = _count_by(fields, lambda f: f["lineage_kind"])
    L.append("- 按全链路：" + " · ".join(f"{LINEAGE_LABELS.get(k, k)} {v}" for k, v in
                                         sorted(lg.items(), key=lambda kv: -kv[1])))
    tg = _count_by(fields, lambda f: f["transform_type"])
    L.append("- 按加工类型：" + " · ".join(f"{label} {sum(tg.get(t, 0) for t in types)}"
                                         for label, types in _TRANSFORM_GROUPS
                                         if sum(tg.get(t, 0) for t in types)))
    dg = _count_by([f for f in fields if f["defined_at"]], lambda f: f["defined_at"])
    if dg:
        L.append("- 加工发生的位置：" + " · ".join(f"{k} {v}" for k, v in sorted(dg.items())))
    og = _count_by(fields, lambda f: ", ".join(f["origin_tables"]) or "常量/变量")
    L.append("- 按来源表：" + " · ".join(f"{k}（{v} 列）" for k, v in sorted(og.items(), key=lambda kv: -kv[1])))
    passthrough = [f["name"] for f in fields if f["lineage_kind"] == "pass_through"]
    L.append("- 全链路直取的列（含义不在本资产定义，是借来的）：" + (", ".join(passthrough) or "无"))
    L.append(f"- 出现在关联条件里的列：{_names_of(dossier, sk['reference_field_ids']) or '无'}")
    kg = _count_by(fields, lambda f: f["type_kind"] or "未知")
    L.append("- 按类型族：" + " · ".join(f"{k} {v}" for k, v in sorted(kg.items(), key=lambda kv: -kv[1])))
    const = [f for f in fields if f["constant_like"]]
    if const:
        L.append("- 常量/变量列：" + " · ".join(f"{f['name']}={_expression(f).split(' AS ')[0]}" for f in const))
    if dossier.get("templates"):
        L.append(f"- 表达式模板相同的列 {len(dossier['templates'])} 组、共 "
                 f"{sum(len(t['member_ids']) for t in dossier['templates'])} 列（同一个模板换参数；只是事实，"
                 "怎么归族由你判断）：")
        for t in dossier["templates"][:20]:
            L.append(f"  - {t['id']}：{len(t['member_ids'])} 列，例 {t['example_member']}（`--stage inspect --template {t['id']}`）")
    L.append("")
    L.append("## 键与约束（事实）")
    L.append(f"- DDL 主键：{', '.join(c['pk']) or '无'}｜唯一键："
             f"{'; '.join('(' + ', '.join(u) + ')' for u in c['unique_keys']) or '无'}｜"
             f"非空列：{', '.join(c['not_null']) or '无'}")
    if not c["ddl_present"]:
        L.append("- 未提供 DDL：主键、唯一键、分区、字段类型都以制品包登记和质量规则为准")
    for fk in c["foreign_keys"]:
        L.append(f"- 外键：({', '.join(fk.get('columns', []))}) → {fk.get('ref_table', '')} "
                 f"({', '.join(fk.get('ref_columns', []))})")
    for d in c["dq"]:
        L.append(f"- 质量规则 {d['rule_number']} {d['rule_name']}［{d['check_type']}/{d['alert_level']}］：`{d['sql']}`")
    if not c["dq"]:
        L.append("- 质量规则：未提供 DQ 制品")
    L.append("")
    L.append("## 关联（事实：主查询、CTE、子查询里的全部关联）")
    for r in relations:
        L.append(f"- {r.get('step_id', '')} {relation_text(r)}")
    if not relations:
        L.append("- 无")
    L.append("")
    L.append("## 工具线索（仅供参考，可能不准——怎么归族、每列是什么角色、一行是什么，由你判断）")
    hint = sk.get("row_type_hint") or {}
    L.append(f"- 行类型线索：{hint.get('kind')}（依据：{'；'.join(hint.get('bases') or []) or '不足'}）")
    for cand in sk["identity_candidates"]:
        extra = [x for x in cand["sources"] if x not in cand["base_labels"]]   # 来源与依据同名时不重复
        L.append(f"- 被键/分组点名的列 [{', '.join(cand['names'])}]：{'、'.join(cand['base_labels'])}"
                 + (f"（{'；'.join(extra)}）" if extra else ""))
    for d in sk.get("dq_unique_rules") or []:
        L.append(f"- 称主键/唯一的质量规则 {d['rule_number']} {d['rule_name']}：`{d['sql']}`（是哪几列由你读）")
    for sid in sk.get("merge_steps") or []:
        L.append(f"- {sid} 是 MERGE 写入：ON 条件在该步 SQL 原文里（`--stage inspect --step {sid}`）")
    L += role_lines(dossier)
    clusters = same_stem_clusters(fields)
    if clusters:
        L.append("- 名字同干的列（骨架里已预填成族，业务名和含义留给你写）：" + "；".join(
            f"{c[0]['stem']} → {', '.join(x['name'] for x in c)}" for c in clusters))
    L.append("- 归族按业务概念归（同一个概念的码值 + 名称、同一个主题的一组属性），**不要按列顺序切**；"
             "族的角色不用写，由成员列的角色推出来")
    L.append("")
    L.append("## 数据检查")
    de = dossier.get("data_evidence") or {}
    checks = de.get("checks") or []
    if checks or de.get("profile"):
        held = sum(1 for c in checks if c.get("holds") is True)
        failed = sum(1 for c in checks if c.get("holds") is False)
        L.append(f"- 已记录 {len(checks)} 笔检查（成立 {held}｜不成立 {failed}｜其余只留证或判不了），"
                 f"行数 {de.get('rows') if de.get('rows') is not None else '未取到'}——明细见 `--stage report`")
    else:
        L.append("- 还没有记录数据检查：以上全部只是静态证据")
    L.append("")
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

def filter_columns(dossier: dict, from_table: str = "", transform: str = "", lineage: str = "",
                   type_kind: str = "", usage: str = "", hint: str = "", search: str = "",
                   template: str = "", role: str = "", shape: str = "") -> list:
    """按条件筛列（都是对事实的筛选，不含判断）。条件之间是与的关系。"""
    fr, tr, lk, tk, us, ht, kw = (str(x or "").strip().lower() for x in
                                  (from_table, transform, lineage, type_kind, usage, hint, search))
    rl, sp = normalize_role(role), str(shape or "").strip().lower()
    shapes = (dossier.get("data_evidence") or {}).get("fields") or {}
    members = set(find_template(dossier, template)["member_ids"]) if template else None
    out = []
    for f in dossier["fields"]:
        if members is not None and f["id"] not in members:
            continue
        if fr and not any(fr in t for t in f["origin_tables"]):
            continue
        if tr and f["transform_type"] != tr:
            continue
        if lk and f["lineage_kind"] != lk:
            continue
        if tk and (f["type_kind"] or "unknown") != tk:
            continue
        if us and not f["usage"].get(us):
            continue
        if ht and (f["role_hint"] or "none") != ht:
            continue
        if rl and normalize_role(f.get("role")) != rl:
            continue
        if sp and ((shapes.get(f["id"]) or {}).get("shape") or "none") != sp:
            continue
        if kw and not (kw in f["name"] or kw in f["comment"].lower()
                       or any(kw in e.lower() for e in f["expressions_by_step"].values())):
            continue
        out.append(f)
    return out


def render_columns(columns: list, total: int = None, expressions: bool = False, limit: int = 400,
                   dossier: dict = None) -> str:
    """列清单 markdown（一行一列的紧凑表；expressions=True 时每列附表达式原文）。"""
    total = len(columns) if total is None else total
    L = [f"# 字段清单（筛出 {len(columns)} 列" + (f"，共 {total} 列" if total != len(columns) else "") + "）"]
    if columns:
        shapes = ((dossier or {}).get("data_evidence") or {}).get("fields") or {}
        has_shape = any((shapes.get(f["id"]) or {}).get("shape") for f in columns[:limit])
        L += ["| 编号 | 列名 | 中文名 | 类型 | 角色（线索） |" + (" 形态（数据） |" if has_shape else "")
              + " 全链路 | 定义步骤 | 来源表 | 键 | 使用 |",
              "|---|---|---|---|---|" + ("---|" if has_shape else "") + "---|---|---|---|---|"]
        for f in columns[:limit]:
            keys = "".join(x for x, ok in (("主", f["is_pk"]), ("唯", f["is_unique"]),
                                           ("分", f["is_partition"]), ("布", f["is_distribute"])) if ok) or "—"
            use = " ".join(f"{label}{f['usage'][k]}" for label, k in
                           (("关联", "join"), ("过滤", "where"), ("分组", "group_by")) if f["usage"].get(k)) or "—"
            src = ", ".join(t.split(".")[-1] for t in f["origin_tables"]) or "常量/变量"
            if f.get("encryption"):
                src += f"（加密 {f['encryption']}）"
            shape = (shapes.get(f["id"]) or {}).get("shape") or ""
            L.append(f"| {f['id']} | {f['name']} | {f['comment']} | {f['type'] or '—'} | "
                     f"{ROLE_LABELS.get(f.get('role') or '', f.get('role') or '—')}"
                     + (f"（{f['role_basis']}）" if f.get("role_basis") else "") + " | "
                     + (f"{SHAPE_LABELS.get(shape, shape) or '—'} | " if has_shape else "")
                     + f"{LINEAGE_LABELS.get(f['lineage_kind'], f['lineage_kind'])} | "
                     f"{f['defined_at'] or '—'} | "
                     f"{src} | {keys} | {use} |")
        if len(columns) > limit:
            L.append(f"| … | 另有 {len(columns) - limit} 列未列出，请缩小筛选条件 | | | | |" + (" |" if has_shape else "")
                     + " | | | | | |")
    if expressions and columns[:limit]:
        L += ["", "## 表达式（引擎整理好的原文；怎么理解由你判断）"]
        for f in columns[:limit]:
            n_steps = len(f.get("producing_steps") or [])
            steps = f"（{n_steps} 个步骤写入，各步表达式见 --stage inspect --field {f['id']}）" if n_steps > 1 else ""
            L.append(f"- {f['id']} {f['name']}{steps}：`{_expression(f)}`")
    L.append("")
    return "\n".join(L)


def inspect_dossier(dossier: dict, template: str = "", field: str = "", step: str = "", search: str = "",
                    limit: int = 60) -> str:
    """按需探查：表达式模板组的成员 / 单列全部证据 / 某一步的全部事实 / 关键字搜索。markdown。"""
    if step:
        s = next((x for x in dossier["asset"]["steps"] if x["step_id"] == step), None)
        if not s:
            return f"未找到步骤 {step}"
        L = [f"# 步骤 {step}：{s['target_table_full'] or s['target_table']}"
             + ("（目标表）" if s["writes_final"] else "（中间表）"), "",
             f"- 写入：{s['delete_mode_label'] or s['write_mode']}"
             + (f"，条件 {s['delete_condition']}" if s["delete_condition"] else ""),
             f"- 引擎写的描述：{s['purpose'] or '—'}；{s['logic'] or '—'}",
             f"- 结构化摘要：{s['structured_summary'] or '—'}"]
        if str(s.get("delete_mode")) == "6":
            L.append("- MERGE 写入：上面 ON 条件里的列就是这一行的身份（由你读，数据验证兜底）")
        if s["where_clause"]:
            L.append(f"- 过滤：{s['where_clause']}")
        if s["group_by"]:
            L.append("- 分组：" + "、".join(s["group_by"]))
        if s["having_clause"]:
            L.append(f"- HAVING：{s['having_clause']}")
        for c in s["ctes"]:
            L.append(f"- CTE {c['name']}：`{c['raw_sql']}`"
                     + (f"｜过滤：{c['where_clause']}" if c["where_clause"] else ""))
        rels = [r for r in dossier["relations"] if r["step_id"] == step]
        if rels:
            L.append("- 这一步的关联（含子查询与 CTE）：")
            L += [f"  - {relation_text(r)}" for r in rels]
        produced = [f for f in dossier["fields"] if step in f["producing_steps"]]
        L.append("- 这一步写到最终表的列：" + (", ".join(f"{f['id']} {f['name']}" for f in produced) or "无"))
        if s.get("raw_sql"):
            L += ["- 取数 SQL 原文（MERGE 步骤只含取数部分；怎么理解由你判断）：", "```sql",
                  s["raw_sql"].strip(), "```"]
        return "\n".join(L) + "\n"
    if template:
        tpl = find_template(dossier, template)
        if not tpl:
            return f"未找到模板 {template}"
        L = [f"# 模板 {tpl['id']}（{len(tpl['member_ids'])} 列）——这些列的表达式是同一个模板换参数",
             f"- 来源表：{', '.join(tpl['origin_tables']) or '常量'}",
             f"- 一个成员的表达式原文：`{tpl['example']}`",
             "- 族怎么归、这一组叫什么，由你判断", ""]
        by_id = {f["id"]: f for f in dossier["fields"]}
        L.append(render_columns([by_id[i] for i in tpl["member_ids"]], expressions=True, dossier=dossier))
        return "\n".join(L) + "\n"
    if field:
        f = find_column(dossier, field)
        if not f:
            return f"未找到字段 {field}"
        tpl_ids = [t["id"] for t in dossier.get("templates") or [] if f["id"] in t["member_ids"]]
        L = [f"# 字段 {f['id']}：{f['name']}",
             f"- 中文名：{f['comment'] or '无'}｜类型：{f['type'] or '未知'}（{f['type_kind'] or '未知'}）",
             f"- 全链路：{LINEAGE_LABELS.get(f['lineage_kind'], f['lineage_kind'])}"
             + (f"｜加工类型：{f['transform_type']}"
                + (f"｜加工发生在 {f['defined_at']}" if f["defined_at"] else "")),
             f"- DDL：主键 {f['is_pk']}｜唯一 {f['is_unique']}｜分区列 {f['is_partition']}｜"
             f"分布键 {f['is_distribute']}｜可空 {f['nullable']}",
             f"- 制品包登记：加密 {f['encryption'] or '无'}｜别名 {f['alias'] or '无'}｜备注 {f['remark'] or '无'}",
             f"- 写入步骤：{', '.join(f['producing_steps'])}",
             f"- 物理来源：{', '.join(p['table'] + '.' + p['field'] for p in f['physical_sources']) or '无（常量/变量）'}",
             f"- 使用：关联 {f['usage']['join']} / 过滤 {f['usage']['where']} / 分组 {f['usage']['group_by']}",
             f"- 角色（线索，由你改）：{ROLE_LABELS.get(f.get('role') or '', f.get('role') or '—')}"
             + (f"——{f['role_basis']}" if f.get("role_basis") else "")
             + f"｜名字同干：{f.get('stem') or '—'}｜表达式模板相同的组：{', '.join(tpl_ids) or '无'}"]
        fe = ((dossier.get("data_evidence") or {}).get("fields") or {}).get(f["id"]) or {}
        if fe:
            rate = fe.get("null_rate")
            L.append(f"- 形态（数据）：{SHAPE_LABELS.get(fe.get('shape') or '', fe.get('shape') or '未知')}"
                     f"｜非空 {_fmt_n(fe.get('notnull'))}｜去重 {_fmt_n(fe.get('distinct'))}｜空值率 "
                     + (f"{rate:.1%}" if rate is not None else "—"))
        for sid, expr in f["expressions_by_step"].items():
            L.append(f"- 表达式（{sid}）：`{expr}`")
        if f["lineage"]:
            L.append("- 血缘链：")
            for h in f["lineage"]:
                L.append(f"  - {h.get('step', '')}：{h.get('source_table', '')}.{h.get('source_field', '')}"
                         f"（{h.get('transform', '')}）"
                         + (f"｜经 CTE {h['cte_name']}" if h.get("cte_name") else ""))
        rels = [relation_text(r) for r in dossier["relations"]
                if (r.get("left") or {}).get("column") == f["name"]
                or (r.get("right") or {}).get("column") == f["name"]]
        if rels:
            L.append("- 出现在这些关联条件里：" + "；".join(rels))
        ev = dossier.get("data_evidence") or {}
        facts = {k: (ev.get("facts") or {}).get(k, {}).get(f["id"]) for k in ("freq", "quant") if (ev.get("facts") or {}).get(k)}
        de = {"fields": (ev.get("fields") or {}).get(f["id"]), **facts} if ev else None
        if de:
            L.append("- 数据证据（画像/取值）：" + json.dumps(de, ensure_ascii=False))
        return "\n".join(L) + "\n"
    if search:
        hits = filter_columns(dossier, search=search)
        return render_columns(hits, total=len(dossier["fields"]), expressions=True, limit=limit,
                              dossier=dossier)
    return render_dossier(dossier)


def find_template(dossier: dict, key: str) -> dict:
    """按编号（T01）找表达式模板组；找不到返回 None。"""
    key = str(key or "").strip().upper()
    return next((t for t in dossier.get("templates") or [] if t["id"] == key), None)


def find_column(dossier: dict, key: str) -> dict:
    """按编号（F012）或列名找列；找不到返回 None。"""
    key = str(key or "").strip()
    return next((f for f in dossier["fields"] if f["id"] == key.upper() or f["name"] == _norm(key)), None)
