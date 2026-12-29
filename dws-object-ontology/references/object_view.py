#!/usr/bin/env python3
"""object_view —— 对象级的「读」：把各表的资产说明书拼成跨表事实。

对象级只读各表的 asset_manual.json（资产本体技能 dws-asset-ontology 的交付物），不读知识草稿、不解析 SQL。
资产级一次只看一张表，资产之间的关系要到这一层才找：这里做的全是「拼」，不含判断——
    各表说什么主体、粒度是什么、怎么取数
    同名列      一个列名出现在哪几张表；每处是否在粒度键里、物理来源是什么
    同源列      列名不同但物理来源相同
    加工里已关联  某张表自己的加工按哪两列关联过 → 落到输入的表上是哪两列
连接怎么认、关系叫什么、基数是多少，由模型判断，并用数据验证。

    load_assets(object_dir, dirs)   按登记表读各表的说明书（dirs 给了就登记）
    build_facts(assets)             跨表事实
    render_facts(facts)             facts.md（`--stage prepare` 落盘并打到 stdout）
    inspect_facts(facts, …)         按表 / 按列 / 按关键字查

Author: 院博
"""

from __future__ import annotations

import json
from pathlib import Path

WORK_DIRNAME = "object"
MANIFEST_NAME = "assets.json"
MANUAL_NAME = "asset_manual.json"
MANIFEST_VERSION = "1"

ROLE_LABELS = {"identity": "标识", "measure": "度量", "category": "分类", "flag": "标志",        # 旧版说明书的族角色
               "time": "时间", "technical": "技术", "descriptive": "描述",
               "relation": "关系", "dimension": "维度", "label": "标签", "attribute": "属性", "audit": "审计"}   # 现在每列一个角色
LINEAGE_LABELS = {"pass_through": "全链路直取", "derived": "有加工", "constant": "常量/变量", "unknown": "未找到"}
ROW_KIND_LABELS = {"object": "对象当前态", "event": "事件", "observation": "观测", "unknown": "未定（证据不足）"}


class ManualError(ValueError):
    """登记的资产目录里没有（或读不了）资产说明书。调用方打印后 exit 2。"""


# ═══════════════════════════════════════════════════════════════
# 位置
# ═══════════════════════════════════════════════════════════════

def work_dir_of(object_dir) -> Path:
    return Path(object_dir) / "_internal" / WORK_DIRNAME


def model_path_of(object_dir) -> Path:
    return Path(object_dir) / "object_model.md"


def manifest_path_of(object_dir) -> Path:
    return work_dir_of(object_dir) / MANIFEST_NAME


# ═══════════════════════════════════════════════════════════════
# 对象目录与登记：对象级在资产级的上一层
#     {对象目录}/                      对象语义模型放这里（object_model.md|json|html，过程件在 _internal/object/）
#     ├── {资产目录A}/                 资产目录是它的直接子文件夹（/analyze 的输出目录，里面有 asset_manual.json）
#     ├── {资产目录B}/                 资产的全部产出都在资产目录里面
#     └── …
# 只指定对象目录：下面的资产目录自动认出来。资产目录散在别处时才用 --assets 逐个指定。
# ═══════════════════════════════════════════════════════════════

DRAFT_RELPATH = Path("_internal") / "knowledge_draft.json"


def write_manifest(object_dir, dirs, mode: str = "explicit") -> Path:
    """登记这组表。mode：auto（从对象目录下认出来的）/ explicit（--assets 指定的）；目录记绝对路径，表名以说明书为准。"""
    p = manifest_path_of(object_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"schema_version": MANIFEST_VERSION, "mode": mode,
                             "assets": [{"dir": str(Path(d).resolve())} for d in dirs]},
                            ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def _read_manifest(object_dir) -> dict:
    p = manifest_path_of(object_dir)
    if not p.exists():
        raise ManualError(f"{object_dir} 还没有登记这组表——先跑一次不带 --assets 的 prepare："
                          f"run.py --object-dir {object_dir}（自动认出下面的资产目录）；"
                          f"资产目录不在这个文件夹下时，带 --assets {{资产目录1}},…")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ManualError(f"{p} 不是合法 JSON：{e}") from None
    if not isinstance(data, dict):
        raise ManualError(f"{p} 的最外层必须是 JSON 对象")
    return data


def read_manifest(object_dir) -> list:
    data = _read_manifest(object_dir)
    dirs = [Path(a["dir"]) for a in (data.get("assets") or []) if isinstance(a, dict) and a.get("dir")]
    if not dirs:
        raise ManualError(f"{manifest_path_of(object_dir)} 里没有登记任何资产目录")
    return dirs


def discover_asset_dirs(object_dir) -> tuple:
    """认出对象目录下的资产目录：直接子文件夹里有 asset_manual.json 的——出了说明书才算一张表。

    返回 (认出的资产目录, 没认出的子文件夹, 只有草稿还没出说明书的子文件夹)。只看一层；对象目录自己的 _internal 不算。
    """
    root = Path(object_dir)
    found, skipped, pending = [], [], []
    if not root.is_dir():
        return found, skipped, pending
    for d in sorted(root.iterdir(), key=lambda x: x.name):
        if not d.is_dir() or d.name == "_internal":
            continue
        if (d / MANUAL_NAME).exists():
            found.append(d)
        elif (d / DRAFT_RELPATH).exists():
            pending.append(d)
        else:
            skipped.append(d)
    return found, skipped, pending


def looks_like_asset_dir(object_dir) -> bool:
    d = Path(object_dir)
    return (d / MANUAL_NAME).exists() or (d / DRAFT_RELPATH).exists()


def registered_assets(object_dir, discover: bool = False) -> tuple:
    """这组表的资产目录：(dirs, mode, skipped)。出了说明书的子文件夹才算资产；只有草稿的不登记，单独提示先去出说明书。

    discover（prepare 且没带 --assets）时按"一个文件夹 = 一个对象"认：对象目录下的资产目录自动认出来并登记
    （以后再 prepare 会重新认一遍，新加进来的表也会带上）；之前是用 --assets 明确登记的，就按登记的来。
    其余情况一律凭登记表。
    """
    if not discover:
        return read_manifest(object_dir), (_read_manifest(object_dir).get("mode") or "explicit"), []
    p = manifest_path_of(object_dir)
    if p.exists() and (_read_manifest(object_dir).get("mode") == "explicit"):
        return read_manifest(object_dir), "explicit", []
    found, skipped, pending = discover_asset_dirs(object_dir)
    if not found:
        if p.exists():
            return read_manifest(object_dir), "auto", skipped
        if looks_like_asset_dir(object_dir):
            raise ManualError(f"{object_dir} 本身像是一个资产目录（里面有 {MANUAL_NAME}）——"
                              f"对象目录是放着几张表的资产目录的那一层文件夹；资产目录在别处时用 --assets 指定")
        hint = "".join(f"\n    python {{dws-asset-ontology 技能目录}}/run.py --asset-dir {d}" for d in pending)
        raise ManualError(f"{object_dir} 下没有认出任何出了说明书的资产目录：直接子文件夹里要有 {MANUAL_NAME}"
                          f"（资产本体技能出的说明书）。" + (f"这几个只有 /analyze 的草稿、还没出说明书，先跑：{hint}" if pending
                                                             else f"资产目录在别处时用 --assets 逐个指定："
                                                                  f"run.py --object-dir {object_dir} --assets {{资产目录1}},…"))
    write_manifest(object_dir, found, mode="auto")
    return found, "auto", skipped


def pending_asset_dirs(object_dir) -> list:
    """对象目录下只有 /analyze 的草稿、还没出说明书的子文件夹——不算资产，但要提醒先去出说明书。"""
    return discover_asset_dirs(object_dir)[2]


def asset_skill_command(asset_dir) -> str:
    return f"python {{dws-asset-ontology 技能目录}}/run.py --asset-dir {asset_dir}"


# ═══════════════════════════════════════════════════════════════
# 读各表的资产说明书
# ═══════════════════════════════════════════════════════════════

def load_manual(asset_dir) -> dict:
    p = Path(asset_dir) / MANUAL_NAME
    if not p.exists():
        raise ManualError(f"{asset_dir} 下没有 {MANUAL_NAME}——先对这张表跑资产本体技能，出了说明书再来：\n"
                          f"    python {{dws-asset-ontology 技能目录}}/run.py --asset-dir {asset_dir}")
    try:
        m = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ManualError(f"{p} 不是合法 JSON：{e}") from None
    if not isinstance(m, dict):
        raise ManualError(f"{p} 的最外层必须是 JSON 对象")
    return m


def _obj(v) -> dict:
    return v if isinstance(v, dict) else {}


def _lst(v) -> list:
    return v if isinstance(v, list) else []


def _tn(t) -> str:
    """表名归一：去引号、转小写，只留 schema.table 两段。"""
    parts = [x for x in str(t or "").strip().strip("`\"[]").lower().split(".") if x]
    return ".".join(parts[-2:])


def _cn(c) -> str:
    return str(c or "").strip().strip("`\"[]").lower()


def asset_record(asset_dir, manual: dict) -> dict:
    """一份资产说明书 → 对象级要用的形状（只选取与整理，不推断）。"""
    row, ar, met, facts = _obj(manual.get("row")), _obj(manual.get("access_rules")), _obj(manual.get("metrics")), _obj(manual.get("facts"))
    cat = _obj(manual.get("catalog"))
    cols = [_obj(c) for c in _lst(cat.get("columns"))]
    groups = [_obj(g) for g in _lst(cat.get("groups"))]
    by_id = {c.get("id"): c for c in cols}
    grain = list(_obj(manual.get("grain")).get("fields") or []) or \
        [by_id[i]["name"] for i in _lst(row.get("grain_fields")) if i in by_id]
    grain = [_cn(g) for g in grain]
    group_of = {f: g for g in groups for f in _lst(g.get("fields"))}
    columns = [{
        "id": c.get("id", ""), "name": c.get("name", ""), "comment": c.get("comment", ""), "type": c.get("type", ""),
        "group": c.get("group") or group_of.get(c.get("id"), {}).get("id", ""),
        "group_name": c.get("group_name") or group_of.get(c.get("id"), {}).get("name", ""),
        "role": c.get("role") or group_of.get(c.get("id"), {}).get("role", ""),
        "lineage_kind": c.get("lineage_kind", ""),
        "origin": [{"table": o.get("table", ""), "field": o.get("field", "")} for o in _lst(c.get("origin")) if _obj(o).get("table")],
        "nullable": c.get("nullable"), "is_pk": bool(c.get("is_pk")), "is_partition": bool(c.get("is_partition")),
        "in_grain": _cn(c.get("name")) in grain,
    } for c in cols if c.get("name")]
    rels = [{k: r.get(k) for k in ("scope", "join_type", "left", "right", "condition", "other_conditions", "text")}
            for r in _lst(facts.get("relations")) if _obj(r)]
    return {
        "dir": str(asset_dir), "manual_path": str(Path(asset_dir) / MANUAL_NAME),
        "name": str(manual.get("asset") or Path(asset_dir).name), "status": manual.get("status", ""),
        "subject": str(row.get("subject") or ""), "one_sentence": str(row.get("one_sentence") or ""),
        "kind": str(row.get("kind") or ""), "grain": grain, "time_basis": str(row.get("time_basis") or ""),
        "update_frequency": str(row.get("update_frequency") or ""), "rows": manual.get("rows"),
        "unique_key": _obj(manual.get("grain")).get("unique_key"),
        "table": str(facts.get("target_table") or ""), "write": str(facts.get("write") or ""),
        "partition_columns": [str(c) for c in _lst(facts.get("partition_columns"))],
        "pk": [str(c) for c in _lst(facts.get("pk"))],
        "source_tables": [str(t) for t in _lst(facts.get("source_tables"))],
        "relations": rels, "columns": columns,
        "groups": [{"id": g.get("id", ""), "name": g.get("name", ""), "role": g.get("role", ""),
                    "meaning": g.get("meaning", ""),
                    "fields": [by_id[i]["name"] for i in _lst(g.get("fields")) if i in by_id]}
                   for g in groups if g.get("id")],
        "enums": [{"column": by_id[e["field"]]["name"] if e.get("field") in by_id else "",
                   "name": e.get("name", ""),
                   "values": [v.get("value") if isinstance(v, dict) else v for v in _lst(e.get("values"))]}
                  for e in _lst(met.get("enums")) if _obj(e).get("field")],
        "must_filters": [{"condition": f.get("condition", ""), "why": f.get("why", ""),
                          "fields": [by_id[i]["name"] for i in _lst(f.get("fields")) if i in by_id]}
                         for f in _lst(ar.get("must_filters")) if _obj(f).get("condition")],
        "counting_notes": str(ar.get("counting_notes") or ""),
        "notes": {"gaps": len(_lst(_obj(manual.get("notes")).get("gaps"))),
                  "reminders": len(_lst(_obj(manual.get("notes")).get("reminders")))},
    }


def load_registered(object_dir, dirs=None, discover: bool = False) -> tuple:
    """这组表的说明书 + 登记方式。返回 (资产记录列表, mode, 没认出的子文件夹)。

    dirs 给了就先登记（--assets）；没给就按登记表；discover 时按"一个文件夹 = 一个对象"重新认（见 registered_assets）。
    哪张表没有说明书抛 ManualError。
    """
    if dirs:
        dirs, mode, skipped = list(dirs), "explicit", []
        write_manifest(object_dir, dirs, mode="explicit")
    else:
        dirs, mode, skipped = registered_assets(object_dir, discover=discover)
    seen, out = set(), []
    for d in dirs:
        key = str(Path(d).resolve())
        if key in seen:
            continue
        seen.add(key)
        out.append(asset_record(d, load_manual(d)))
    return out, mode, skipped


def load_assets(object_dir, dirs=None, discover: bool = False) -> list:
    """只要资产记录列表的简写（夹具与测试用）。"""
    return load_registered(object_dir, dirs=dirs, discover=discover)[0]


# ═══════════════════════════════════════════════════════════════
# 拼跨表事实
# ═══════════════════════════════════════════════════════════════

def build_facts(assets: list) -> dict:
    subjects, by_name, by_origin = {}, {}, {}
    for a in assets:
        subjects.setdefault(a["subject"] or "（未写主体）", []).append(a["name"])
        for c in a["columns"]:
            place = {"asset": a["name"], "id": c["id"], "column": c["name"], "group": c["group"], "role": c["role"],
                     "in_grain": c["in_grain"], "is_pk": c["is_pk"], "lineage_kind": c["lineage_kind"],
                     "origin": sorted(f"{o['table']}.{o['field']}" for o in c["origin"])}
            by_name.setdefault(c["name"], []).append(place)
            for o in c["origin"]:
                by_origin.setdefault(f"{_tn(o['table'])}.{_cn(o['field'])}", []).append(
                    {"asset": a["name"], "column": c["name"], "lineage_kind": c["lineage_kind"]})
    shared = []
    for name, places in by_name.items():
        if len({p["asset"] for p in places}) < 2 or all(p["role"] in ("technical", "audit") for p in places):
            continue                      # 技术列（加工留痕）在哪张表里都一样，不列
        origins = {tuple(p["origin"]) for p in places}
        shared.append({"name": name, "places": places, "same_origin": len(origins) == 1 and all(origins)})
    shared.sort(key=lambda x: (-len({p["asset"] for p in x["places"]}), x["name"]))
    same_origin = [{"origin": o, "places": ps} for o, ps in by_origin.items()
                   if len({p["column"] for p in ps}) > 1 and len({p["asset"] for p in ps}) > 1]   # 跨表的才算，表内的加工不算
    same_origin.sort(key=lambda x: (-len(x["places"]), x["origin"]))
    return {"assets": assets,
            "subjects": [{"subject": s, "assets": names} for s, names in subjects.items()],
            "shared_names": shared, "same_origin": same_origin, "etl_hits": _etl_hits(assets, by_origin),
            "same_grain": same_grain(assets)}


def same_grain(assets: list) -> list:
    """粒度键（去掉分区列）相同的表：可能是同一份数据（视图与底表、重复接入）。只列事实，是不是重复由模型核对。"""
    groups = {}
    for a in assets:
        k = tuple(sorted({g.lower() for g in a["grain"]} - {c.lower() for c in a["partition_columns"]}))
        if k:
            groups.setdefault(k, []).append(a)
    return [{"columns": list(k), "assets": [{"asset": a["name"], "rows": a.get("rows")} for a in g]}
            for k, g in groups.items() if len(g) > 1]


def _etl_hits(assets: list, by_origin: dict) -> list:
    """某张表自己的加工把两个物理列关联过 → 这两个物理列在输入的表里各是哪一列。"""
    hits, seen = [], set()
    for a in assets:
        for r in a["relations"]:
            l, rt = _obj(r.get("left")), _obj(r.get("right"))
            if not (l.get("table") and l.get("column") and rt.get("table") and rt.get("column")):
                continue
            lk = f"{_tn(l['table'])}.{_cn(l['column'])}"
            rk = f"{_tn(rt['table'])}.{_cn(rt['column'])}"
            pairs = sorted({(x["asset"], x["column"], y["asset"], y["column"])
                            for x in by_origin.get(lk, []) for y in by_origin.get(rk, [])
                            if (x["asset"], x["column"]) != (y["asset"], y["column"])})
            key = (a["name"], lk, rk)
            if not pairs or key in seen:
                continue
            seen.add(key)
            hits.append({"asset": a["name"], "scope": r.get("scope", ""), "join_type": r.get("join_type", ""),
                         "left": lk, "right": rk, "pairs": pairs,
                         "text": r.get("text") or f"{l['table']}.{l['column']} = {rt['table']}.{rt['column']}"})
    return hits


# ═══════════════════════════════════════════════════════════════
# 渲染
# ═══════════════════════════════════════════════════════════════

def _cell(text) -> str:
    return str(text if text is not None else "").replace("|", "｜").replace("\n", " ")


def _place(assets: dict, p: dict) -> str:
    a = assets[p["asset"]]
    return (f"| {p['asset']} | {p['id']} | {_cell(p['group'])} | {ROLE_LABELS.get(p['role'], p['role'] or '—')} | "
            f"{'是' if p['in_grain'] else '否'} | {LINEAGE_LABELS.get(p['lineage_kind'], p['lineage_kind'] or '—')} | "
            f"{_cell('、'.join(p['origin']) or '常量/变量')} | {_cell(a['table'] or '（说明书里没有目标表）')} |")


def render_facts(facts: dict, max_lines: int = 400) -> str:
    assets = {a["name"]: a for a in facts["assets"]}
    L = [f"# 跨表事实：{len(assets)} 张表", "",
         "> 工具从各表的资产说明书里拼出来的**事实**，不含判断。哪些表算同一个对象、用哪两列连、"
         "关系叫什么、基数是多少，由你判断，并用数据验证。", ""]
    L += ["## 输入的表", "", "| 表 | 主体 | 粒度键 | 目标表 | 写入 | 说明书 |", "|---|---|---|---|---|---|"]
    for a in facts["assets"]:
        L.append(f"| {a['name']} | {_cell(a['subject'] or '未写')} | {_cell(', '.join(a['grain']) or '未写')} | "
                 f"{_cell(a['table'] or '—')} | {_cell(a['write'] or '—')} | "
                 f"{a['status'] or '—'}（缺口 {a['notes']['gaps']}｜提醒 {a['notes']['reminders']}） |")
    L += ["", "## 每张表说什么", ""]
    for a in facts["assets"]:
        L.append(f"### {a['name']}")
        L.append(f"- 一句话：{a['one_sentence'] or '未写'}")
        L.append(f"- 主体：{a['subject'] or '未写'}｜类型：{ROW_KIND_LABELS.get(a['kind'], a['kind'] or '未写')}｜"
                 f"粒度键：{', '.join(a['grain']) or '未写'}（在粒度键里 = 这个组合在表里唯一）")
        L.append(f"- 目标表：`{a['table'] or '—'}`｜写入：{a['write'] or '—'}｜分区列：{', '.join(a['partition_columns']) or '无'}｜"
                 f"DDL 主键：{', '.join(a['pk']) or '未声明'}｜行数：{a['rows'] if a['rows'] is not None else '未取到'}")
        L.append(f"- 时间口径：{a['time_basis'] or '未写'}｜更新频率：{a['update_frequency'] or '未写'}")
        if a["must_filters"]:
            L.append("- 必带条件：" + "；".join(f"`{f['condition']}`（{f['why']}）" for f in a["must_filters"]))
        if a["counting_notes"]:
            L.append(f"- 计数注意：{a['counting_notes']}")
        L.append("- 族：" + "；".join(f"{g['id']} {g['name']}（{ROLE_LABELS.get(g['role'], g['role'] or '—')}：{', '.join(g['fields'])}）"
                                   for g in a["groups"]))
        if a["source_tables"]:
            L.append(f"- 来源表：{'、'.join(f'`{t}`' for t in a['source_tables'])}")
        L.append("")
    if facts.get("same_grain"):
        L += ["## 粒度键相同的表（疑似重复，由你核对）", "",
              "去掉分区列后粒度键一样：行数也相同的多半是同一份数据（视图与底表、重复接入），核对后在 sources 里留一张、"
              "另一张在 note 里注明；行数不同的只是粒度相同。"]
        for g in facts["same_grain"]:
            L.append("- 粒度键 `" + ", ".join(g["columns"]) + "`：" + "、".join(
                f"{x['asset']}（{'行数未知' if x.get('rows') is None else str(x['rows']) + ' 行'}）" for x in g["assets"]))
        L.append("")
    L += ["## 按主体分组", ""]
    for s in facts["subjects"]:
        L.append(f"- {s['subject']}：{'、'.join(s['assets'])}")
    L += ["", "## 同名列（一个列名出现在多张表里；技术列不列）", "",
          "是不是同一个东西由你判断：物理来源相同是线索之一；不同源的要看含义，并用数据验证。"
          "快照表之间的关联通常还要带上数据日期。", ""]
    for s in facts["shared_names"]:
        names = sorted({p["asset"] for p in s["places"]})
        tag = "物理来源相同" if s["same_origin"] else "物理来源不同"
        L += [f"### {s['name']} —— {len(names)} 张表（{tag}）", "",
              "| 表 | 列编号 | 族 | 角色 | 在粒度键里 | 取数方式 | 物理来源 | 目标表 |", "|---|---|---|---|---|---|---|---|"]
        L += [_place(assets, p) for p in s["places"]]
        L.append("")
    if not facts["shared_names"]:
        L += ["- 没有同名列", ""]
    L += ["## 同源列（列名不同，物理来源相同）", ""]
    for s in facts["same_origin"]:
        L.append(f"- `{s['origin']}`：" + "、".join(f"{p['asset']}.{p['column']}（{LINEAGE_LABELS.get(p['lineage_kind'], p['lineage_kind'] or '—')}）"
                                             for p in s["places"]))
    if not facts["same_origin"]:
        L.append("- 没有")
    L += ["", "## 加工里已关联的（某张表自己的加工，按哪两列关联过）", ""]
    for h in facts["etl_hits"]:
        L.append(f"- {h['asset']} 的加工（{_cell(h['scope'])}，{_cell(h['join_type'])}）：{_cell(h['text'])}")
        for x1, y1, x2, y2 in h["pairs"]:
            L.append(f"  - 落到输入的表上：{x1}.{y1} ↔ {x2}.{y2}")
    if not facts["etl_hits"]:
        L += ["- 没有", ""]
    L += ["", "## 枚举与状态取值", ""]
    for a in facts["assets"]:
        for e in a["enums"]:
            L.append(f"- {a['name']}.{e['column']} {e['name']}：{'、'.join(str(v) for v in e['values'])}")
    L.append("")
    if len(L) > max_lines:
        L = L[:max_lines] + [f"…（共 {len(L)} 行，只显示前 {max_lines} 行；看细用 `--stage inspect --column 列名` / `--asset 表名`）", ""]
    return "\n".join(L)


# ═══════════════════════════════════════════════════════════════
# 查
# ═══════════════════════════════════════════════════════════════

def inspect_facts(facts: dict, asset: str = "", column: str = "", search: str = "", limit: int = 60) -> str:
    """按表 / 按列 / 按关键字查事实。没查到时返回以「未找到」开头的文本。"""
    assets = {a["name"]: a for a in facts["assets"]}
    if asset:
        hit = [a for n, a in assets.items() if asset.lower() in n.lower()]
        if not hit:
            return f"未找到表 {asset!r}（登记的表：{'、'.join(assets)}）"
        out = render_facts({"assets": hit, "subjects": [], "shared_names": [], "same_origin": [], "etl_hits": []})
        rel = [h for h in facts["etl_hits"] if h["asset"] in {a["name"] for a in hit}]
        return out + "\n## 加工里已关联的\n" + ("\n".join(
            f"- {h['asset']}（{h['scope']}，{h['join_type']}）：{h['text']} → " + "；".join(f"{x1}.{y1} ↔ {x2}.{y2}" for x1, y1, x2, y2 in h["pairs"])
            for h in rel) or "- 没有") + "\n"
    if column:
        col = _cn(column)
        sh = [s for s in facts["shared_names"] if col == _cn(s["name"])]
        places = sh[0]["places"] if sh else [{"asset": a["name"], "id": c["id"], "column": c["name"], "group": c["group"],
                                              "role": c["role"], "in_grain": c["in_grain"], "lineage_kind": c["lineage_kind"],
                                              "origin": sorted(f"{o['table']}.{o['field']}" for o in c["origin"])}
                                             for a in facts["assets"] for c in a["columns"] if _cn(c["name"]) == col]
        if not places:
            return f"未找到列 {column!r}"
        L = [f"## 列 {places[0]['column']} —— {len({p['asset'] for p in places})} 张表", "",
             "| 表 | 列编号 | 族 | 角色 | 在粒度键里 | 取数方式 | 物理来源 | 目标表 |", "|---|---|---|---|---|---|---|---|"]
        L += [_place(assets, p) for p in places]
        rel = [h for h in facts["etl_hits"] if any(col in (_cn(y1), _cn(y2)) for _, y1, _, y2 in h["pairs"])]
        L += ["", "加工里已关联的："] + ([f"- {h['asset']}（{h['scope']}，{h['join_type']}）：{h['text']} → " +
                                       "；".join(f"{x1}.{y1} ↔ {x2}.{y2}" for x1, y1, x2, y2 in h["pairs"]) for h in rel] or ["- 没有"])
        return "\n".join(L) + "\n"
    if search:
        q = search.lower()
        rows = []
        for a in facts["assets"]:
            for c in a["columns"]:
                if q in f"{c['name']} {c['comment']} {c['group_name']}".lower():
                    rows.append(f"- {a['name']}.{c['name']}（{c['comment']}｜{c['group']} {c['group_name']}｜"
                                f"{ROLE_LABELS.get(c['role'], c['role'] or '—')}｜{'在粒度键里' if c['in_grain'] else '不在粒度键里'}）")
        if not rows:
            return f"未找到含 {search!r} 的列（只搜列名、中文名、族名）"
        return "\n".join(rows[:limit]) + (f"\n…（共 {len(rows)} 条，只显示前 {limit} 条）" if len(rows) > limit else "") + "\n"
    return render_facts(facts)
