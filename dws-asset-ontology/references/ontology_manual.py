#!/usr/bin/env python3
"""ontology_manual —— 资产说明书的结构化内容（manual.json）：结构说明、空骨架、提醒、渲染。

说明书由模型从头写：一行是什么、取数规则、每列是什么含义、度量口径，都是模型的判断。
工具只做四件事，而且前三件同出一个结构定义（SPEC）——说明文档、空骨架、形状检查不会对不上：
    manual_schema_doc()          结构说明 + 怎么记检查（`--stage schema` 打给模型看）
    manual_skeleton(dossier)      一张空骨架，省得手敲括号
    check_manual(m, dossier)      提醒（不拦）：只守两条底线，其余只提醒
    asset_facts(dossier)          这张表自己的加工事实（目标表、来源表、加工里的关联；工具取，模型不写）
    render_manual(m, dossier)     渲染成 Markdown 说明书（与 asset_report.html 同级）
    render_html(full)             渲染成 asset_manual.html（给人看的视图，与 md、json 同一份内容）

两条底线（用户定的）：
    列要全        每一列都要归进一个族（技术列单独成族）——没归的算缺口
    查没查数据如实 状态升到「已验证」，要求所声明的粒度键恰好被一笔成立的检查验证过；
                  写了 data（数据验证过）的信息要引用一笔有结论的检查编号，否则提醒
其余一律是提醒：确认程度用词、角色用词、枚举取值在表达式里找得到吗、依据写了吗、矛盾带依据了吗……
说明书永远能出，缺口和提醒写在抬头。**没有待确认清单**：输入的事实是稳定的，产出就是确定的，
只有事实之间对不上才进 conflicts。

结构（schema 2.0，五个要素 + 矛盾 + 背景）：
    row           一行是什么：一句话、关于谁、类型、粒度键、时间口径、更新频率
    access_rules  取数规则：必带条件及原因、分区与取数范围、新鲜度、计数加总的注意点
    catalog       列目录：按族（业务名、同义说法、含义、角色、成员列、变化轴、单位…）
    metrics       度量口径：度量（定义、算法模板、过滤、时间窗、能否加总）、枚举、分类规则
    conflicts     矛盾：只放事实之间对不上的地方，每条带依据
    background    背景资料：建设背景、设计思路等，记下用在了哪条信息上
工具另补一块 facts（这张表自己的加工事实）。说明书只说这张表自己的情况——资产之间的关系要到对象级
（dws-object-ontology）才知道，这里不记。

Author: 院博
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from ontology_checks import (CLAIM_DOC, SHAPE_LABELS, actual_values, check_map, cited_ids, field_flags, field_summary,
                             grain_status, questions, surprises)
from ontology_view import (LINEAGE_LABELS, ROLES, ROLE_DOC, ROLE_LABELS, ROLE_ORDER, name_stem,
                            normalize_role, relation_text, same_stem_clusters)

MANUAL_SCHEMA_VERSION = "2.0"

ROLE_WORDS = " / ".join(f"{v} {k}" for k, v in ROLE_LABELS.items())          # 度量 measure / 维度 dimension / …
ROW_KINDS = ("object", "event", "observation", "unknown")
ROW_KIND_LABELS = {"object": "对象当前态", "event": "事件", "observation": "观测",
                   "unknown": "未定（证据不足）"}
CONFIRMATIONS = ("static", "data")
CONFIRMATION_LABELS = {"static": "从草稿事实得出", "data": "数据验证过"}
CONF_DOC = ("确认程度：static（从草稿里的事实得出）或 data（数据验证过，evidence 里要引用检查编号，"
            "如 C003；成立或不成立都算）；不写按 static")

# ── 结构的唯一出处：说明文档、空骨架、形状检查都从这里生成 ──
# (路径, 类型, 必填, 说明)   类型：str / str[] / obj / obj[]；必填的数组可以是为空的
SPEC = [
    ("schema_version", "str", True, f'固定写 "{MANUAL_SCHEMA_VERSION}"'),
    ("asset", "str", True, "资产目录名（概要抬头里的名字），原样填"),
    ("background", "obj[]", False, "背景资料（可选）：建设背景、设计思路等，能读就读"),
    ("row", "obj", True, "一行是什么"),
    ("row.one_sentence", "str", True, "一句话说清这张表"),
    ("row.subject", "str", True, "关于哪个业务对象"),
    ("row.kind", "str", True,
     "类型：" + " / ".join(f"{k}（{v}）" for k, v in ROW_KIND_LABELS.items()) + "；建议值，可自己写"),
    ("row.grain_fields", "str[]", True, "粒度键：哪几列唯一确定一行（字段编号）"),
    ("row.unique_key", "bool", False, "这张表有没有唯一键：确实没有唯一键（事件流水、允许重复的记录）就写 false——粒度键照样写，"
                                      "验证时用一笔检查证明它确实重复（如 key_cnt < row_cnt、dup_cnt > 0），成立照样到已验证；不写按有唯一键算"),
    ("row.time_basis", "str", False, "时间口径（快照还是流水、按什么时间）"),
    ("row.update_frequency", "str", False, "更新频率"),
    ("row.evidence", "str[]", False, "依据：指向概要 / 列清单里的事实；数据验证过的写检查编号（如 C003）"),
    ("row.confirmation", "str", False, CONF_DOC),
    ("access_rules", "obj", True, "取数规则"),
    ("access_rules.must_filters", "obj[]", False, "必带条件"),
    ("access_rules.partition", "obj", False, "分区"),
    ("access_rules.partition.column", "str", False, "分区列（字段编号）"),
    ("access_rules.partition.how_to_pick_latest", "str", False, "怎么取最新一期"),
    ("access_rules.partition.data_range", "str", False, "数据范围"),
    ("access_rules.partition.evidence", "str[]", False, "依据"),
    ("access_rules.freshness", "str", False, "数据新鲜度"),
    ("access_rules.counting_notes", "str", False, "计数和加总的注意点"),
    ("access_rules.evidence", "str[]", False, "依据"),
    ("catalog", "obj", True, "列目录"),
    ("catalog.groups", "obj[]", True, "族：**每一列恰好属于一个族**，技术列单独成族；按业务概念归，不要按列顺序切"),
    ("catalog.roles", "obj", False, "每列的角色：字段编号 → " + ROLE_WORDS + "。骨架按线索预填了初始值（中文），由你改；"
                     "写别的词也行，按属性探索。粒度不设角色——哪几列在粒度键里由 row.grain_fields 声明"),
    ("metrics", "obj", True, "度量口径"),
    ("metrics.measures", "obj[]", False, "度量"),
    ("metrics.enums", "obj[]", False, "枚举"),
    ("metrics.rules", "obj[]", False, "分类规则"),
    ("conflicts", "obj[]", True, "矛盾：只放事实之间对不上的地方，没有就留空数组"),
]
ITEMS = {
    "background": "每项 source（资料名）、readable（true/false）、used_for（用在了哪些信息上）",
    "access_rules.must_filters": "每项 condition（条件原文）、why（为什么必带）、fields（涉及的列）、evidence",
    "catalog.roles": "角色的意思：" + "；".join(f"{ROLE_LABELS[k]}＝{ROLE_DOC[k]}" for k in ROLES),
    "catalog.groups": "每项 id（P01…）、name（业务名）、aliases（同义说法）、meaning（这一族的含义）、"
                      "fields（成员列的字段编号；可以写模板编号 T01 代指它的全部成员）、axis（变化轴）、unit（单位）、"
                      "nullable_meaning（空值是什么意思）、evidence、confirmation。族的角色不用写，由成员列的角色推出来",
    "metrics.measures": "每项 name、group（想挂在哪个族上展示就填它的编号，可省；度量的列不必都在这个族里）、"
                        "fields、definition、template（算法模板）、filters、time_window、"
                        "additive（一句话：能不能加总、怎么加）、unit、evidence、confirmation",
    "metrics.enums": "每项 field、name、values（每项 value、label）、evidence、confirmation",
    "metrics.rules": "每项 name、fields、text（规则内容）、template、evidence、confirmation（这条规则有没有被数据验证过）",
    "conflicts": "每项 kind（随手写是什么矛盾）、text、fields、evidence（哪两件事对不上、各自从哪看到）",
}
# 没写就算缺口的必填项（其余必填项没写只提醒）
CORE = ("row.one_sentence", "row.subject", "row.kind", "row.grain_fields", "catalog.groups")
_TYPE_LABEL = {"str": "字符串", "str[]": "字符串数组", "obj": "对象", "obj[]": "对象数组", "bool": "布尔（true / false）"}


# ═══════════════════════════════════════════════════════════════
# 结构说明与空骨架（都从 SPEC 生成）
# ═══════════════════════════════════════════════════════════════

def manual_schema_doc() -> str:
    """结构说明（markdown）——`--stage schema` 打印给模型看。与骨架、形状检查同出 SPEC。"""
    L = [f"# 资产说明书结构（schema {MANUAL_SCHEMA_VERSION}）", "",
         "一张资产一份说明书，JSON 对象，由你从头写（`prepare` 阶段会落一份空骨架 `manual_skeleton.json`，"
         "另存为 `manual.json` 再填）。五个要素：一行是什么、取数规则、列目录（按族）、度量口径、矛盾。", "",
         "| 字段 | 必填 | 写什么 |", "|---|---|---|"]
    for path, kind, req, doc in SPEC:
        cell = doc + (f"。{ITEMS[path]}" if path in ITEMS else "")
        L.append(f"| `{path}` | {'是' if req else '否'} | {_cell(cell)} |")
    L += ["", "## 工具只守两条底线，其余只提醒（不拦出稿）", "",
          "1. **列要全**：每一列恰好属于一个族（`catalog.groups[].fields`），技术列单独成族。"
          "没归的列是缺口，`--stage check` 会列出来。",
          "2. **查没查数据要如实**：状态升到「已验证」，要求你声明的粒度键恰好被一笔成立的检查验证过"
          "（`--stage log --fields <粒度键> --claim …`）。写了 `data` 的信息要在 evidence 里引用检查编号"
          "（成立或不成立都算）。",
          "",
          "不成立的检查要有下文：主张和数据冲突，要么改说明书、要么写进 conflicts，都在依据里引用那笔的编号；"
          "没引用的是缺口。说明书声明的枚举取值和数据不一致（多出来的值没写进 conflicts）也是缺口。",
          "",
          "其余都只是提醒：角色或用词不在建议范围、枚举取值在表达式原文和记下的实际取值里都找不到、"
          "必带条件没提到所列的列、没写依据、矛盾没带依据、某个族像按列顺序切的。说明书照样出，提醒写在抬头。",
          "族怎么归、每列是什么角色、一行是什么，由你判断；骨架预填的只是初始值（每列的角色、名字同干的簇、技术列）。",
          "**没有待确认清单**：输入的事实是稳定的，产出就是确定的；只有事实之间对不上才进 `conflicts`。",
          "", "说明书只说**这张表自己的情况**。这张表和别的表怎么连，资产级不知道，也不在这里记——"
          "关系要到对象级（技能 `dws-object-ontology`，读本技能出的各表 asset_manual.json）才找。"
          "工具会把自己从知识草稿里取的加工事实（目标表、来源表、加工里的关联）补进 `facts`，不用你写。",
          "", CLAIM_DOC]
    return "\n".join(L) + "\n"


def manual_skeleton(dossier: dict) -> dict:
    """一份骨架：空结构 + 克制的预填——每列的角色初始值（一个词，带线索）、技术列成族、名字同干的簇成族。

    预填的只有最明显的：同干簇的名字和含义留空由模型写，其余的族留给模型归。不含别的判断。
    """
    sk = {"schema_version": MANUAL_SCHEMA_VERSION, "asset": dossier["asset"]["name"]}
    for path, kind, _req, _doc in SPEC[2:]:
        parent, key = _locate(sk, path, create=True)
        parent[key] = [] if kind in ("str[]", "obj[]") else {} if kind == "obj" else None if kind == "bool" else ""
    fields = dossier["fields"]
    sk["catalog"]["roles"] = {f["id"]: ROLE_LABELS[f["role"]] for f in fields if f.get("role") in ROLE_LABELS}
    groups = []

    def group(fields_, **kw):
        g = {"id": f"P{len(groups) + 1:02d}", "name": "", "aliases": [], "meaning": "", "fields": [f["id"] for f in fields_],
             "axis": "", "unit": "", "nullable_meaning": "", "evidence": [], "confirmation": "static"}
        g.update(kw)
        groups.append(g)

    audit = [f for f in fields if f.get("role") == "audit"]
    if len(audit) >= 2:
        group(audit, name="技术列", meaning="审计、批次、常量列，不进业务语义", evidence=["工具预填：常量/变量列、列名像审计列"])
    for c in same_stem_clusters(fields):
        group(c, evidence=[f"工具预填：名字同干 {c[0].get('stem') or name_stem(c[0]['name'])}（去掉 id/name/type/lvl 这类后缀后相同）；"
                           "业务名和含义由你写，可以合并、拆开"])
    sk["catalog"]["groups"] = groups
    return sk


def load_manual(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save_manual(manual: dict, path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(manual, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


# ═══════════════════════════════════════════════════════════════
# 小工具
# ═══════════════════════════════════════════════════════════════

def _locate(obj, path: str, create: bool = False):
    """路径 → (所在的容器, 末级键)。上级不是对象（也没让建）时返回 (None, 键)。"""
    parts = path.split(".")
    cur = obj
    for key in parts[:-1]:
        if not isinstance(cur, dict):
            return None, parts[-1]
        if key not in cur or not isinstance(cur[key], dict):
            if create and key not in cur:
                cur[key] = {}
            else:
                return None, parts[-1]
        cur = cur[key]
    return (cur if isinstance(cur, dict) else None), parts[-1]


def _get(manual, path: str, default=None):
    parent, key = _locate(manual, path)
    if parent is None or key not in parent:
        return default
    v = parent[key]
    return default if v is None else v


def _empty(v) -> bool:
    return v is None or v == "" or v == [] or v == {}


def _strs(v) -> list:
    """依据之类的字段：写得再随便也尽量当字符串数组读。"""
    if v is None:
        return []
    if isinstance(v, str):
        return [v] if v.strip() else []
    if isinstance(v, (list, tuple)):
        return [str(x) for x in v if x is not None and str(x).strip()]
    return [str(v)]


def _items(manual, path: str) -> list:
    """对象数组：不是列表就当空，列表里不是对象的项跳过。"""
    v = _get(manual, path, [])
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _obj(v) -> dict:
    return v if isinstance(v, dict) else {}


def _logic_texts(dossier: dict, ids) -> str:
    """这些列的表达式原文（拼成一段小写文本，供取值落地检查）。"""
    by = {f["id"]: f for f in dossier["fields"]}
    return "\n".join(e for i in ids if i in by for e in by[i]["expressions_by_step"].values()).lower()


def _literal_in(value: str, text: str) -> bool:
    """取值是否作为字面量出现在表达式原文里：带引号的字符串，或独立的数字。不看大小写。"""
    v, low = str(value).strip(), str(text).lower()
    if not v:
        return False
    vl = v.lower()
    if f"'{vl}'" in low or f'"{vl}"' in low:
        return True
    return re.fullmatch(r"[\w.+-]+", vl) is not None and \
        re.search(r"(?<![\w.])" + re.escape(vl) + r"(?![\w.])", low) is not None


# ═══════════════════════════════════════════════════════════════
# 提醒（不拦）
# ═══════════════════════════════════════════════════════════════

_GENERIC_COMMENT_WORDS = ("代码", "名称", "编号", "标志", "日期", "时间", "金额", "数量", "类型", "等级", "是否", "标识",
                          "字段", "信息", "代码", "编码", "描述", "备注", "统计", "口径")


def _comment_keys(text: str) -> set:
    """注释里的字二元组（去掉通用词），用来粗看两条注释有没有共同点。"""
    s = re.sub(r"[\s（）()：:，,。；;、/\-—_|\[\]【】]+", "", str(text or ""))
    for w in _GENERIC_COMMENT_WORDS:
        s = s.replace(w, "")
    return {s[i:i + 2] for i in range(len(s) - 1)}


def _looks_sliced_by_order(by: dict, dossier: dict, members: list) -> bool:
    """成员列编号连续、名字和注释却两两没有共同点：像按列顺序切的。至少 4 列才看（两三列的族碰巧相邻很正常）。

    有共同点 = 名字同干、或名字开头有相同的词（is_hold_dep 和 is_hold_wea 同有 hold）、或注释有相同的词组、
    或同一个表达式模板的成员。只提醒，不拦。
    """
    nums = sorted(int(by[i]["id"][1:]) for i in members if i in by and by[i]["id"][1:].isdigit())
    if len(nums) < 4 or nums[-1] - nums[0] + 1 != len(nums):
        return False
    members = [i for i in members if i in by]
    if all(by[i].get("role") == "audit" for i in members):
        return False                                   # 技术列本来就该单独成族，名字各不相同是正常的
    templates = [set(t["member_ids"]) for t in dossier.get("templates") or []]
    if any(all(i in tp for i in members) for tp in templates):
        return False
    keys = {i: _comment_keys(by[i].get("comment")) for i in members}
    heads = {i: {t for t in str(by[i]["name"]).lower().split("_") if t and t not in ("is", "has", "flag", "ind")}
             - _WINDOW_WORDS for i in members}
    pairs = related = 0
    for a in members:
        for b in members:
            if a < b:
                pairs += 1
                if (by[a].get("stem") or name_stem(by[a]["name"])) == (by[b].get("stem") or name_stem(by[b]["name"])) \
                        or heads[a] & heads[b] or keys[a] & keys[b]:
                    related += 1
    return pairs and related * 2 < pairs            # 多数成员之间没有共同点才算


_WINDOW_WORDS = {"cur", "m1", "m2", "m3", "m6", "m12", "ytd", "mtd", "d1", "w1", "q1", "h1", "prev", "last", "ly", "lm", "ld"}


def _mentioned_in_conflicts(manual, fid: str, value: str) -> bool:
    """这个取值有没有在针对这一列的矛盾里被点到（按整个词找，'C' 不算被 'CD' 点到）。"""
    token = re.compile(r"(?<![\w.])" + re.escape(str(value)) + r"(?![\w.])")
    for c in _items(manual, "conflicts"):
        fields = [str(x or "").strip().upper() for x in (_list(c.get("fields")) if isinstance(c.get("fields"), list) else [])]
        if fid in fields and token.search(str(c.get("text") or "")):
            return True
    return False


def check_manual(manual, dossier: dict) -> dict:
    """对说明书做一遍检查，返回 {gaps, reminders, status, grain}。

    gaps       缺口：没写核心内容、有列没归族。有缺口状态停在草稿。
    reminders  提醒：其余一切，不影响出稿。
    status     verified（没有缺口，且所声明的粒度键被一笔成立的检查验证过）/ draft
    """
    gaps, reminders = [], []

    def gap(where, message):
        gaps.append({"where": where, "message": message})

    def remind(where, message):
        reminders.append({"where": where, "message": message})

    no_grain = {"done": False, "holds": None, "check_id": None}
    if not isinstance(manual, dict):
        gap("$", "说明书必须是 JSON 对象")
        return {"gaps": gaps, "reminders": reminders, "status": "draft", "grain": no_grain}

    # ── 形状：直接从 SPEC 走一遍 ──
    for path, kind, req, _doc in SPEC:
        parent, key = _locate(manual, path)
        if parent is None:
            remind(path, "上级不是对象，这一项读不到")
            continue
        v = parent.get(key)
        if _empty(v) or (kind == "str" and isinstance(v, str) and not v.strip()):
            if req and kind in ("str", "str[]"):
                (gap if path in CORE else remind)(path, f"{path} 没写")
            continue          # catalog.groups 为空由下面的「列要全」报缺口，不重复报
        ok = {"str": isinstance(v, str), "str[]": isinstance(v, list),
              "obj": isinstance(v, dict), "obj[]": isinstance(v, list), "bool": isinstance(v, bool)}[kind]
        if not ok:
            remind(path, f"{path} 应为{_TYPE_LABEL[kind]}，现在是 {type(v).__name__}，按空的读")
    if manual.get("schema_version") != MANUAL_SCHEMA_VERSION:
        remind("schema_version",
               f"schema_version 应为 {MANUAL_SCHEMA_VERSION}，现在是 {manual.get('schema_version')!r}")
    if manual.get("asset") != dossier["asset"]["name"]:
        remind("asset", f"asset 应为资产目录名 {dossier['asset']['name']!r}，现在是 {manual.get('asset')!r}")

    by = {f["id"]: f for f in dossier["fields"]}
    cmap = check_map(dossier)

    def ids_ok(value, where, expand_into=None) -> list:
        """字段编号 / 列名 / 模板编号（T01 代指它的全部成员）→ 字段编号列表。"""
        out = []
        templates = {t["id"]: t for t in dossier.get("templates") or []}
        for i in value if isinstance(value, list) else []:
            key = str(i or "").strip()
            if key.upper() in templates:
                out += [x for x in templates[key.upper()]["member_ids"] if x not in out]
                continue
            fid = key.upper() if key.upper() in by else key
            if fid not in by:
                remind(where, f"字段 {i!r} 不存在（列的编号见 `--stage fields`；也可以写模板编号 T01 代指它的全部成员）")
            elif fid not in out:
                out.append(fid)
        return out

    def support(item: dict, where):
        """写了 data 的信息有没有引用一笔有结论的检查（成立或不成立都算——否证也是数据验证）；没有就提醒。"""
        cited = cited_ids(_strs(item.get("evidence")))
        for cid in cited:
            if cid not in cmap:
                remind(where, f"引用的检查 {cid} 不存在（编号见 verification_report.md）")
        judged = [c for c in cited if c in cmap and cmap[c].get("holds") in (True, False)]
        if str(item.get("confirmation") or "static") == "data" and not judged:
            remind(where, "写了 data（数据验证过），但 evidence 里没有引用有结论的检查——"
                          "在 evidence 里写检查编号（如 C003，成立或不成立都算）；没查过就改回 static")
        conf = str(item.get("confirmation") or "").strip()
        if conf and conf not in CONFIRMATIONS:
            remind(where, f"确认程度 {conf!r} 不在 {CONFIRMATIONS} 里，按原样显示")

    no_evidence = []

    # ── 一行是什么 ──
    row = _obj(manual.get("row"))
    if str(row.get("kind") or "") not in ROW_KINDS and str(row.get("kind") or "").strip():
        remind("row.kind", f"类型 {row.get('kind')!r} 不在建议值 {ROW_KINDS} 里，按原样显示")
    grain = ids_ok(row.get("grain_fields"), "row.grain_fields")
    if str(row.get("one_sentence") or "").strip() and not _strs(row.get("evidence")):
        no_evidence.append("row")
    support(row, "row")

    # ── 取数规则 ──
    ar = _obj(manual.get("access_rules"))
    for n, fl in enumerate(_items(manual, "access_rules.must_filters")):
        w = f"access_rules.must_filters[{n}]"
        cond = str(fl.get("condition") or "").strip()
        fids = ids_ok(fl.get("fields"), w + ".fields")
        if not cond:
            remind(w + ".condition", "必带条件没写条件原文")
        elif fids and not any(by[i]["name"] in cond.lower() for i in fids):
            remind(w, f"条件原文 {cond!r} 里没有出现所列的任何一列——条件和列对不上")
        if not str(fl.get("why") or "").strip():
            remind(w + ".why", "没写这条条件为什么必带")
    part = _obj(ar.get("partition"))
    if part.get("column"):
        pid = ids_ok([part["column"]], "access_rules.partition.column")
        if pid and dossier["constraints"]["ddl_present"] and not by[pid[0]]["is_partition"]:
            remind("access_rules.partition.column", f"{by[pid[0]]['name']} 不是 DDL 声明的分区列")

    # ── 每列的角色（粒度不设角色，由 row.grain_fields 声明）──
    roles = {}
    for key, val in _obj(_obj(manual.get("catalog")).get("roles")).items():
        fid = str(key or "").strip().upper()
        fid = fid if fid in by else fid.lower()
        if fid not in by:
            remind("catalog.roles", f"字段 {key!r} 不存在（列的编号见 `--stage fields`）")
            continue
        r = normalize_role(val)
        if r not in ROLES:
            remind("catalog.roles", f"{by[fid]['name']} 的角色 {val!r} 不在 {ROLE_WORDS} 里，按属性探索")
        roles[fid] = r if r in ROLES else "attribute"

    def role_of(fid: str) -> str:
        return roles.get(fid) or (by.get(fid) or {}).get("role") or "attribute"

    # ── 列目录（按族）+ 列要全 ──
    place, group_ids, group_fields = {}, set(), {}
    for n, g in enumerate(_items(manual, "catalog.groups")):
        w = f"catalog.groups[{n}]"
        gid = str(g.get("id") or "").strip()
        if not gid:
            remind(w + ".id", "族的编号没写（如 P01）")
        elif gid in group_ids:
            remind(w + ".id", f"族编号 {gid} 重复")
        gid = gid or f"#{n}"
        group_ids.add(gid)
        if not str(g.get("name") or "").strip():
            remind(w + ".name", "族的业务名没写")
        if not str(g.get("meaning") or "").strip() and any(role_of(i) != "audit" for i in
                                                           (_list(g.get("fields")) if isinstance(g.get("fields"), list) else [])):
            remind(w + ".meaning", "没写这一族的含义")          # 技术列成族的可以不写
        members = ids_ok(g.get("fields"), w + ".fields", by)
        group_fields[gid] = members
        if not members:
            remind(w + ".fields", "族的成员列是空的")
        elif _looks_sliced_by_order(by, dossier, members):
            remind(w, "这一族的成员列编号连续、名字和注释却没有共同点——像按列顺序切的；"
                      "按业务概念归（同一个概念的码值 + 名称、同一个主题的属性）")
        for i in members:
            place.setdefault(i, []).append(gid)
        if not _strs(g.get("evidence")):
            no_evidence.append(gid)
        support(g, w)
    unassigned = [f for f in dossier["fields"] if not place.get(f["id"])]
    if unassigned:
        gap("catalog.groups", f"{len(unassigned)} 列没有归进任何族：" +
            "、".join(f"{f['id']} {f['name']}" for f in unassigned))
    dup = [f for f in dossier["fields"] if len(place.get(f["id"]) or []) > 1]
    if dup:
        remind("catalog.groups", f"{len(dup)} 列同时归进了多个族：" +
               "；".join(f"{f['name']}（{'、'.join(place[f['id']])}）" for f in dup[:20]))

    # ── 度量口径 ──
    for n, m in enumerate(_items(manual, "metrics.measures")):
        w = f"metrics.measures[{n}]"
        if not str(m.get("name") or "").strip():
            remind(w + ".name", "度量名没写")
        if not str(m.get("definition") or "").strip():
            remind(w + ".definition", "度量的定义没写")
        ids_ok(m.get("fields"), w + ".fields")
        gid = str(m.get("group") or "")
        if gid and gid not in group_fields:
            remind(w + ".group", f"度量挂的族编号 {gid!r} 没有定义")      # 度量的列可以跨族，不提醒
        if not _strs(m.get("evidence")):
            no_evidence.append(str(m.get("name") or w))
        support(m, w)
    for n, e in enumerate(_items(manual, "metrics.enums")):
        w = f"metrics.enums[{n}]"
        fid = (ids_ok([e.get("field")], w + ".field") or [None])[0]
        values = e.get("values") if isinstance(e.get("values"), list) else []
        data_backed = str(e.get("confirmation") or "static") == "data" and any(
            c in cmap and cmap[c].get("holds") in (True, False) for c in cited_ids(_strs(e.get("evidence"))))
        if not values:
            remind(w + ".values", "枚举取值是空的")
        else:
            logic, actual = _logic_texts(dossier, [fid]), [str(v) for v in actual_values(dossier, fid)]
            declared = [str((v or {}).get("value")) for v in values if isinstance(v, dict)]
            if fid and not data_backed:
                lost = [v for v in declared if not _literal_in(v, logic) and v not in actual]
                if lost:
                    remind(w, f"枚举取值 {lost} 在 {by[fid]['name']} 的表达式原文和记下的实际取值里都找不到——没有依据。"
                              "查一次实际取值就能坐实（画像的频次表，或 --stage log --kind 取值 --claim \"v in (…)\"），或删掉没有依据的取值")
            if fid and actual:                                   # 探到了实际取值：数据里多出来的值要么补上、要么写进矛盾
                extra = [v for v in actual if v not in declared and not _mentioned_in_conflicts(manual, fid, v)]
                if extra:
                    gap(w, f"枚举取值与数据不一致：{by[fid]['name']} 在数据里还有 {extra}，没写进 values，也没写进 conflicts"
                           "——补上取值和含义（画像报告里有各值的行数），或把问题写进 conflicts")
        if not _strs(e.get("evidence")):
            no_evidence.append(str(e.get("name") or w))
        support(e, w)
    for n, r in enumerate(_items(manual, "metrics.rules")):
        w = f"metrics.rules[{n}]"
        if not str(r.get("text") or "").strip():
            remind(w + ".text", "规则内容没写")
        if not _strs(r.get("evidence")):
            no_evidence.append(str(r.get("name") or w))
        support(r, w)

    # ── 矛盾：每条带依据 ──
    for n, c in enumerate(_items(manual, "conflicts")):
        w = f"conflicts[{n}]"
        if not str(c.get("text") or "").strip():
            remind(w + ".text", "矛盾内容没写")
        ids_ok(c.get("fields"), w + ".fields")
        if not _strs(c.get("evidence")):
            remind(w + ".evidence", "矛盾要带依据：哪两件事对不上、各自从哪看到")

    if no_evidence:
        remind("evidence", f"有 {len(no_evidence)} 条信息没写依据：{'、'.join(no_evidence[:12])}"
              + ("…" if len(no_evidence) > 12 else ""))

    # ── 不成立的检查要有下文：主张和数据冲突，要么改说明书，要么写进矛盾——都要在依据里引用它 ──
    cited_everywhere = set(cited_ids(json.dumps(manual, ensure_ascii=False)))
    for c in cmap.values():
        actual = "；".join(c.get("actual") or [])
        if c.get("holds") is False and c["id"] not in cited_everywhere:
            gap("data_evidence", f"{c['id']} 不成立（数据实际：{actual or '见检查报告'}）还没有下文：数据就是这样 → 改说明书或写进 "
                                 f"conflicts，并在依据里引用 {c['id']}；主张或 SQL 写错了 → 改了重查，重查后在依据里写"
                                 f"「{c['id']} 当时主张写错，Cxxx 重查成立」")
        elif c.get("holds") is None and c.get("claim") and c["id"] not in cited_everywhere:
            remind("data_evidence", f"{c['id']} 判不了（{c.get('note') or '见检查报告'}）——主张或 SQL 有问题就改了重查，"
                                    f"重查后在依据里写「{c['id']} 当时写错，Cxxx 重查成立」")

    gs = grain_status(dossier, grain)
    if _obj(manual.get("row")).get("unique_key") is False:       # 声明没有唯一键：也要用数据证明，证明的是"确实重复"
        if not gs["done"]:
            remind("row.unique_key", "声明没有唯一键，就要用一笔检查证明：对着粒度键这几列查重复（如 key_cnt < row_cnt、dup_cnt > 0），"
                                     "成立才算验证过")
        elif gs["holds"] is False:
            remind("row.unique_key", f"声明没有唯一键，但检查 {gs['check_id']} 不成立——要么这几列其实唯一，"
                                     "要么主张写反了（要写成「确实重复」的方向）")
    status = "verified" if (not gaps and gs["holds"] is True) else "draft"
    return {"gaps": gaps, "reminders": reminders, "status": status, "grain": gs}


def format_notes(result: dict, limit: int = 500) -> str:
    """提醒清单（人读，带定位）。缺口在前，全量列出；提醒在后。"""
    gaps, reminders = result["gaps"], result["reminders"]
    if not gaps and not reminders:
        return "没有提醒"
    L = []
    if gaps:
        L.append(f"缺口 {len(gaps)} 条（改了才能到已验证）：")
        L += [f"- {g['where']}：{g['message']}" for g in gaps[:limit]]
    if reminders:
        L.append(f"提醒 {len(reminders)} 条（不影响出稿）：")
        L += [f"- {r['where']}：{r['message']}" for r in reminders[:limit]]
    if len(gaps) > limit or len(reminders) > limit:
        L.append(f"…（列得太多，各只显示前 {limit} 条）")
    return "\n".join(L)


# ═══════════════════════════════════════════════════════════════
# 补全逐列明细 + 渲染
# ═══════════════════════════════════════════════════════════════

def _name(dossier: dict, fid: str) -> str:
    return next((f["name"] for f in dossier["fields"] if f["id"] == fid), fid)


def _c(item: dict, cmap: dict) -> str:
    """确认程度一栏：用词 + 引用到的成立检查。"""
    label = str(item.get("confirmation") or "static")
    text = CONFIRMATION_LABELS.get(label, label)
    ids = [i for i in cited_ids(_strs(item.get("evidence"))) if i in cmap and cmap[i].get("holds") in (True, False)]
    return text + (f"（{'、'.join(ids)}）" if ids and label == "data" else "")


def _n(v) -> str:
    if v is None:
        return "未取到"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def _ev(items, limit: int = 3) -> str:
    items = _strs(items)
    return "；".join(items[:limit]) + ("…" if len(items) > limit else "")


def _names(by, ids, limit=12) -> str:
    names = [by[i]["name"] for i in (ids or []) if i in by]
    return ", ".join(names[:limit]) + (f" …（共 {len(names)} 列）" if len(names) > limit else "")


def _cell(text) -> str:
    """表格单元格：竖线与换行转义。"""
    return str(text if text is not None else "").replace("|", "｜").replace("\n", " ")


def _short(message: str, limit: int = 600) -> str:
    return message if len(message) <= limit else message[:limit] + "…（完整清单见 --stage check）"


def _list(v) -> list:
    return v if isinstance(v, list) else []


def materialize(manual: dict, dossier: dict) -> dict:
    """说明书的全量结构化内容：模型写的部分 + 工具补的逐列明细、提醒与数据检查。"""
    manual = manual if isinstance(manual, dict) else {}
    groups = _items(manual, "catalog.groups")
    templates = {t["id"]: t for t in dossier.get("templates") or []}
    by_id = {f["id"]: f for f in dossier["fields"]}

    def member_ids(g) -> list:
        out = []
        for i in _list(g.get("fields")):
            if isinstance(i, str) and i.strip().upper() in templates:
                out += [x for x in templates[i.strip().upper()]["member_ids"] if x not in out]
            elif isinstance(i, str):
                key = i.strip()
                fid = key.upper() if key.upper() in by_id else key
                if fid in by_id and fid not in out:
                    out.append(fid)
        return out

    group_of = {i: g for g in groups for i in member_ids(g)}
    by = set(by_id)
    raw_roles = _obj(_obj(manual.get("catalog")).get("roles"))
    roles, shown = {}, {}
    for f in dossier["fields"]:
        raw = raw_roles.get(f["id"]) if f["id"] in raw_roles else raw_roles.get(f["name"])
        r = normalize_role(raw)
        roles[f["id"]] = r if r in ROLES else (f.get("role") if f.get("role") in ROLES else "attribute")   # 探索按这个
        shown[f["id"]] = ROLE_LABELS.get(roles[f["id"]], roles[f["id"]]) if not (raw and r not in ROLES) else str(raw)
    for g in groups:                                   # 族的角色由成员列推：成员里最多的那种
        rs = [roles[i] for i in member_ids(g)]
        g["role"] = max(sorted(set(rs), key=ROLE_ORDER.get), key=rs.count) if rs else ""
    de = dossier.get("data_evidence") or {}
    de_fields = de.get("fields") or {}
    columns = []
    for f in dossier["fields"]:
        g = group_of.get(f["id"]) or {}
        fe = de_fields.get(f["id"]) or {}
        columns.append({
            "id": f["id"], "name": f["name"], "comment": f["comment"], "type": f["type"],
            "group": g.get("id", ""), "group_name": g.get("name", ""), "role": roles[f["id"]], "role_shown": shown[f["id"]],
            "role_initial": f.get("role", ""), "role_basis": f.get("role_basis", ""),
            "lineage_kind": f["lineage_kind"], "defined_at": f["defined_at"],
            "transform_type": f["transform_type"],
            "origin": [{"table": p["table"], "field": p["field"]} for p in f["physical_sources"]],
            "expressions": f["expressions_by_step"],
            "nullable": f["nullable"], "is_pk": f["is_pk"], "is_unique": f["is_unique"],
            "is_partition": f["is_partition"], "is_distribute": f["is_distribute"],
            "data": {k: fe[k] for k in ("shape", "notnull", "distinct", "min", "max", "len_min", "len_avg", "len_max",
                                        "blank", "zero", "neg", "null_rate") if k in fe},
            "data_text": field_summary(de, dossier, f["id"]) if fe.get("shape") else "",
        })
    checks = [{"id": c["id"], "kind": c.get("check_kind", ""),
               "fields": [_name(dossier, i) for i in c.get("fields") or []],
               "purpose": c.get("purpose", ""), "claim": c.get("claim", ""), "holds": c.get("holds")}
              for c in de.get("checks") or []]
    result = check_manual(manual, dossier)
    out = dict(manual)
    out["catalog"] = {"groups": groups, "columns": columns, "roles": shown}
    uk = _obj(manual.get("row")).get("unique_key")
    out["grain"] = {"fields": [_name(dossier, i) for i in _list(_obj(manual.get("row")).get("grain_fields")) if i in by],
                    "holds": result["grain"]["holds"], "check_id": result["grain"]["check_id"],
                    "unique_key": uk if isinstance(uk, bool) else None}
    out["draft_analysis_time"] = dossier.get("provenance", {}).get("analysis_time", "")
    out["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    out["status"] = result["status"]
    out["notes"] = {"gaps": result["gaps"], "reminders": result["reminders"]}
    out["rows"] = de.get("rows")
    out["data_checks"] = checks
    facts = de.get("facts") or {}
    prof = de.get("profile") or {}
    out["profile"] = ({
        "statements_done": prof.get("statements_done", 0), "statements_total": prof.get("statements_total", 0),
        "missing": prof.get("missing") or [],
        "surprises": surprises(dossier, manual), "questions": questions(dossier, manual),
        "key": {**facts.get("key", {}), "names": [_name(dossier, i) for i in (facts.get("key") or {}).get("fields") or []]},
        "maps": [{**m, "a_name": _name(dossier, m["a"]), "b_name": _name(dossier, m["b"])} for m in facts.get("map", {}).values()],
        "fd": [{"a": _name(dossier, a), "bs": [_name(dossier, b) for b, r in others.items() if r["holds"]]} for a, others in facts.get("fd", {}).items()],
    } if de.get("rows") else None)
    out["facts"] = asset_facts(dossier)
    return out


def asset_facts(dossier: dict) -> dict:
    """这张表自己的加工事实，全部取自知识草稿，模型不写：目标表、写入方式、来源表、加工里的关联。

    只是这张表自己的情况，不是资产之间的关系——下游（对象级）拿它写 SQL、当「加工中已关联」的证据。
    """
    a = dossier["asset"]
    relations, seen = [], set()
    for r in dossier.get("relations") or []:
        text = relation_text(r)
        key = (r.get("scope", ""), text)
        if key in seen:
            continue
        seen.add(key)
        relations.append({"step_id": r.get("step_id", ""), "scope": r.get("scope", ""), "join_type": r.get("join_type", ""),
                          "left": dict(r.get("left") or {}), "right": dict(r.get("right") or {}),
                          "condition": r.get("condition", ""), "other_conditions": list(r.get("other_conditions") or []),
                          "text": text})
    tables = sorted({p["table"] for f in dossier["fields"] for p in f["physical_sources"] if p.get("table")})
    return {"target_table": a["target_full"], "table_comment": a.get("table_comment", ""),
            "write": a.get("write", {}).get("label") or a.get("write", {}).get("strategy", ""),
            "write_detail": a.get("write", {}).get("detail", ""),
            "partition_columns": list(a.get("partition", {}).get("columns") or []),
            "pk": list(dossier.get("constraints", {}).get("pk") or []),
            "source_tables": tables, "relations": relations}


def render_manual(manual: dict, dossier: dict, round_no: int = 1) -> str:
    """资产说明书，Markdown。与 asset_manual.json（结构化全量内容）同源。永远能出（manual 是对象即可）。"""
    by = {f["id"]: f for f in dossier["fields"]}
    manual = manual if isinstance(manual, dict) else {}
    full = materialize(manual, dossier)
    a = dossier["asset"]
    result = check_manual(manual, dossier)
    row, ar, metrics = _obj(manual.get("row")), _obj(manual.get("access_rules")), _obj(manual.get("metrics"))
    groups = _items(manual, "catalog.groups")
    cmap = check_map(dossier)
    gs = result["grain"]
    gaps, reminders = result["gaps"], result["reminders"]
    state = "已验证" if result["status"] == "verified" else "草稿"
    why = "" if result["status"] == "verified" else (
        f"（{len(gaps)} 处缺口；粒度键{'已被检查但未成立' if gs['holds'] is False else '还没用数据验证'}）"
        if gaps else "（粒度键还没用数据验证）" if gs["holds"] is None else "（粒度键被数据否证）")
    note = (f"提醒 {len(gaps) + len(reminders)} 条：缺口 {len(gaps)}｜提醒 {len(reminders)}"
            if (gaps or reminders) else "没有提醒")
    L = [f"# 资产说明书：{a['name']}", ""]
    L.append(f"> 状态：**{state}**{why}｜第 {round_no} 轮｜生成时间 {full['generated_at'][:16]}｜{note}")
    L += ["", f"目标表：`{a['target_full']}`" + (f"（{a['table_comment']}）" if a["table_comment"] else ""),
          f"基于知识草稿（分析时间 {full['draft_analysis_time'] or '未记录'}）；行数 {_n(full['rows'])}", ""]
    if gaps or reminders:
        L.append("## 提醒")
        if gaps:
            L.append(f"### 缺口 {len(gaps)} 条（改了才能到已验证）")
            L += [f"- {_cell(g['where'])}：{_cell(_short(g['message']))}" for g in gaps]
        if reminders:
            L += ["", f"### 提醒 {len(reminders)} 条（不影响出稿）"]
            L += [f"- {_cell(r['where'])}：{_cell(_short(r['message']))}" for r in reminders]
        L.append("")
    L += ["## 一句话", str(row.get("one_sentence") or ""), ""]
    no_key = _obj(full.get("grain")).get("unique_key") is False
    grain_verdict = {True: f"已验证：没有唯一键（{gs['check_id']}）" if no_key else f"成立（{gs['check_id']}）",
                     False: f"不成立（{gs['check_id']}）", None: "未验证"}[gs["holds"]]
    L += ["## 一行是什么",
          f"- 类型：**{ROW_KIND_LABELS.get(row.get('kind'), row.get('kind') or '未写')}**"
          f"｜关于：{row.get('subject') or '未写'}",
          f"- 粒度键：{_names(by, [i for i in _list(row.get('grain_fields')) if i in by]) or '未写'}｜"
          f"数据验证：{grain_verdict}",
          f"- 时间口径：{row.get('time_basis') or '未写'}｜更新频率：{row.get('update_frequency') or '未写'}",
          f"- 确认程度：{_c(row, cmap)}｜依据：{_ev(row.get('evidence'))}", ""]
    L.append("## 取数规则")
    filters = _items(manual, "access_rules.must_filters")
    if filters:
        L += ["| 必带条件 | 为什么必带 | 涉及的列 |", "|---|---|---|"]
        for fl in filters:
            L.append(f"| `{_cell(fl.get('condition'))}` | {_cell(fl.get('why'))} | "
                     f"{_cell(_names(by, [i for i in _list(fl.get('fields')) if i in by]))} |")
    else:
        L.append("- 无必带条件")
    part = _obj(ar.get("partition"))
    if part.get("column"):
        L.append(f"- 分区：按 `{by[part['column']]['name'] if part['column'] in by else part['column']}` 取数"
                 + (f"；取最新：{_cell(part.get('how_to_pick_latest'))}" if part.get("how_to_pick_latest") else "")
                 + (f"；数据范围：{_cell(part.get('data_range'))}" if part.get("data_range") else ""))
    if ar.get("freshness"):
        L.append(f"- 数据新鲜度：{_cell(ar.get('freshness'))}")
    if ar.get("counting_notes"):
        L.append(f"- 计数与加总：{_cell(ar.get('counting_notes'))}")
    if _strs(ar.get("evidence")):
        L.append(f"- 依据：{_ev(ar.get('evidence'))}")
    L.append("")
    facts = full["facts"]
    L += ["## 加工事实（这张表自己的情况，工具从知识草稿取）",
          f"- 目标表：`{facts['target_table']}`｜写入：{_cell(facts['write'] or '—')}"
          + (f"（{_cell(facts['write_detail'])}）" if facts["write_detail"] else "")
          + f"｜分区列：{', '.join(facts['partition_columns']) or '无'}｜DDL 主键：{', '.join(facts['pk']) or '未声明'}",
          f"- 来源表：{'、'.join(f'`{t}`' for t in facts['source_tables']) or '无（常量/变量）'}"]
    if facts["relations"]:
        L.append("- 加工里的关联：")
        L += [f"  - {_cell(r['text'])}" for r in facts["relations"]]
    else:
        L.append("- 加工里没有关联（单表加工）")
    L.append("")
    L += ["## 列目录", "### 按族",
          "| 族 | 业务名 | 同义说法 | 含义 | 角色 | 列数 | 变化轴 | 单位 | 空值含义 | 确认程度 |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for g in sorted(groups, key=lambda x: ROLE_ORDER.get(x.get("role"), 99)):
            L.append(f"| {g.get('id', '')} | {_cell(g.get('name'))} | {_cell('、'.join(map(str, _list(g.get('aliases')))))} | "
                     f"{_cell(g.get('meaning'))} | {ROLE_LABELS.get(g.get('role'), g.get('role') or '—')} | "
                     f"{len(_list(g.get('fields')))} | {_cell(g.get('axis') or '—')} | {_cell(g.get('unit') or '—')} | "
                     f"{_cell(g.get('nullable_meaning') or '—')} | {_c(g, cmap)} |")
    if not groups:
        L.append("| — | 还没有归族 | | | | 0 | | | | |")
    L += ["", "### 逐列明细", "| 编号 | 列名 | 中文名 | 类型 | 角色 | 族 | 全链路 | 物理来源 | 可空 | 数据（画像/取值） |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for col in full["catalog"]["columns"]:
        origin = ", ".join(f"{p['table'].split('.')[-1]}.{p['field']}" for p in col["origin"]) or "常量/变量"
        data = ", ".join(f"{SHAPE_LABELS.get(v, v) if k == 'shape' else k}={_n(v)}" for k, v in col["data"].items() if k != "shape")
        data = (SHAPE_LABELS.get(col["data"].get("shape"), "") + "｜" if col["data"].get("shape") else "") + data
        L.append(f"| {col['id']} | {col['name']} | {_cell(col['comment'])} | {col['type'] or '—'} | "
                 f"{col['role_shown'] or '—'} | "
                 f"{col['group'] or '—'} | {LINEAGE_LABELS.get(col['lineage_kind'], col['lineage_kind'])} | "
                 f"{_cell(origin)} | "
                 f"{'可空' if col['nullable'] is True else '非空' if col['nullable'] is False else '未知'} | "
                 f"{_cell(data or '—')} |")
    L += ["", "## 度量口径", "### 度量", "| 度量 | 定义 | 算法模板 | 过滤 | 时间窗 | 能否加总 | 单位 | 确认程度 |",
          "|---|---|---|---|---|---|---|---|"]
    measures = _items(manual, "metrics.measures")
    for m in measures:
        ad = m.get("additive")
        additive = ad if isinstance(ad, str) else (
            "；".join(f"{k}：{v}" for k, v in ad.items()) if isinstance(ad, dict) else "")
        L.append(f"| {_cell(m.get('name'))} | {_cell(m.get('definition'))} | {_cell(m.get('template') or '—')} | "
                 f"{_cell('；'.join(map(str, _list(m.get('filters')))) or '—')} | "
                 f"{_cell(m.get('time_window') or '—')} | {_cell(additive or '—')} | "
                 f"{_cell(m.get('unit') or '—')} | {_c(m, cmap)} |")
    if not measures:
        L.append("- 无")
    L += ["", "### 枚举"]
    enums = _items(manual, "metrics.enums")
    if enums:
        L += ["| 枚举 | 列 | 取值 | 确认程度 |", "|---|---|---|---|"]
        for e in enums:
            vals = "、".join(
                f"{v.get('value')}={v.get('label')}"
                if isinstance(v, dict) and v.get("label") and v.get("label") != v.get("value")
                else str(v.get("value") if isinstance(v, dict) else v)
                for v in _list(e.get("values")))
            L.append(f"| {_cell(e.get('name'))} | {_names(by, [e.get('field')] if e.get('field') in by else [])} | "
                     f"{_cell(vals)} | {_c(e, cmap)} |")
    else:
        L.append("- 无")
    L += ["", "### 分类规则"]
    rules = _items(manual, "metrics.rules")
    for r in rules:
        L.append(f"- **{_cell(r.get('name'))}**（{_names(by, [i for i in _list(r.get('fields')) if i in by])}）："
                 f"{_cell(r.get('text'))}"
                 + (f"｜模板：`{_cell(r.get('template'))}`" if r.get("template") else "")
                 + (f"｜确认程度：{_c(r, cmap)}" if r.get("confirmation") else "")
                 + (f"｜依据：{_ev(r.get('evidence'))}" if _strs(r.get("evidence")) else ""))
    if not rules:
        L.append("- 无")
    checks = full["data_checks"]
    held = sum(1 for c in checks if c["holds"] is True)
    failed = sum(1 for c in checks if c["holds"] is False)
    L += ["", "## 依据与数据检查",
          f"- 粒度键唯一性：{grain_verdict}｜行数 {_n(full['rows'])}｜检查 {len(checks)} 笔"
          + (f"：成立 {held}｜不成立 {failed}｜其余只留证或判不了" if checks else "")]
    for c in checks:
        verdict = {True: "成立", False: "不成立",
                   None: "只留证，不下结论" if not c["claim"] else "判不了"}[c["holds"]]
        L.append(f"- {c['id']} {_cell(c['kind'])}" + (f"（{', '.join(c['fields'])}）" if c["fields"] else "")
                 + f"：{c['purpose'] or '—'}" + (f"｜主张 `{_cell(c['claim'])}`" if c["claim"] else "")
                 + f" → {verdict}")
    dead = [f["name"] for f in dossier["fields"] if field_flags(dossier).get(f["id"]) == "all_null"]
    if dead:
        L.append(f"- 基础画像里恒空的列：{', '.join(dead)}")
    if not checks and full["rows"] is None:
        L.append("- 尚未记录任何数据检查：以上内容全部只有静态证据")
    L += ["", "## 矛盾提示"]
    conflicts = _items(manual, "conflicts")
    for c in conflicts:
        L.append(f"- {_cell(c.get('kind') or '矛盾')}：{_cell(c.get('text'))}"
                 + (f"（{_names(by, [i for i in _list(c.get('fields')) if i in by])}）" if c.get("fields") else "")
                 + (f"｜依据：{_ev(c.get('evidence'))}" if _strs(c.get("evidence")) else ""))
    if not conflicts:
        L.append("- 无")
    background = [b for b in _list(manual.get("background")) if isinstance(b, dict)]
    if background:
        L += ["", "## 背景资料"]
        for b in background:
            L.append(f"- {_cell(b.get('source'))}（{'已读' if b.get('readable', True) else '读不了，未采用'}）"
                     + (f"：用在了 {'、'.join(map(str, b.get('used_for') or []))}" if b.get("used_for") else ""))
    L.append("")
    return "\n".join(L)


# ═══════════════════════════════════════════════════════════════
# HTML 视图（给人看的；与 Markdown、json 同一份内容）
# ═══════════════════════════════════════════════════════════════

TEMPLATE = Path(__file__).resolve().parent / "templates" / "asset_manual_view.html"


def render_html(full: dict, template: str = "") -> str:
    """asset_manual.html：全量结构化内容塞进自带数据的页面。模板里只有一个 __PAYLOAD__ 槽。"""
    tpl = template or TEMPLATE.read_text(encoding="utf-8")
    payload = json.dumps(full, ensure_ascii=False).replace("</", "<\\/")
    return tpl.replace("__PAYLOAD__", payload)
