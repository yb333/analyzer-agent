#!/usr/bin/env python3
"""生成"机会点"对象语义模型的样例（纸面样例，不是技能）。

    python3 tests/fixtures/object_level/_build_sample.py

做的事：
  1. 五张合成资产各过一遍真实引擎（落知识草稿），各写一份资产说明书（_reference_manuals：我充当模型），
     粒度键检查在 sqlite 假库上真跑 → 状态已验证
  2. 对象语义模型（object_model：我充当模型，按本体的方式组织）：定义（标识、状态、分类）/ 属性 / 组成部分 /
     关系（类型不设枚举，样例里有关联、组合、来源——证据取自引擎的真实产出，跨表检查真跑）/ 动作（对象上发生的
     事及其记录位置）/ 数据映射（映射到资产）。关系与动作用名字互相引用，不另设编号。
     只存关系不存取数路径，路径在提问时从关系里现算
  3. 落到 docs/samples/object_level/：object_model.json、object_model.html（视图）、assets/*/asset_manual.md|json

设计上它是对象级的输入样例 + 参考模型；以后做对象级技能时，这套夹具和参考模型就是测试的底子。
"""

import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
sys.path.insert(0, str(ROOT / "dws-pipeline-analyzer" / "references"))
sys.path.insert(0, str(ROOT / "dws-asset-ontology" / "references"))
sys.path.insert(0, str(HERE))

from pipeline_core import run_from_dir  # noqa: E402

import ontology_checks as ovc  # noqa: E402
import ontology_manual as om  # noqa: E402
import ontology_view as ov  # noqa: E402
from _opp_build import ASSETS  # noqa: E402
from _reference_manuals import asset_manual  # noqa: E402
from _opp_sim import DATE, make_db, run_sql  # noqa: E402

OUT = ROOT / "docs" / "samples" / "object_level"
GRAIN = {"DIM_CUSTOMER": ["cust_id"], "DWB_OPP_INFO_D": ["opp_id", "data_date"], "DWB_OPP_PLAN_D": ["plan_id", "data_date"],
         "DWB_OPP_FCST_M": ["opp_id", "fcst_month", "data_date"], "DWB_OPP_APPROVAL_D": ["apply_no", "data_date"]}
INFO, PLAN, FCST, APPL, CUST = "DWB_OPP_INFO_D", "DWB_OPP_PLAN_D", "DWB_OPP_FCST_M", "DWB_OPP_APPROVAL_D", "DIM_CUSTOMER"


# ── 资产这一层：知识草稿 + 资产说明书 ──

def build_assets(con):
    """每张资产：引擎落草稿 → 粒度键检查（真跑）→ 资产说明书。返回 {资产名: (dossier, manual, 结果)}。"""
    out = {}
    for a in ASSETS:
        name = a["name"]
        tmp = Path(tempfile.mkdtemp(prefix="obj_sample_"))
        shutil.copytree(HERE / name, tmp / "x")
        with contextlib.redirect_stdout(io.StringIO()):
            k = run_from_dir(str(tmp / "x"), include_dq=True, channel="evidence")["knowledge"]
        k.get("meta", {}).pop("_timings", None)
        k["meta"]["analysis_time"] = "2026-01-01 00:00:00"
        d = ov.build_dossier(k, asset_name=name)
        d["data_evidence"] = ovc.judge(d, [])
        t = run_sql(con, f"SELECT (SELECT COUNT(*) FROM (SELECT DISTINCT {', '.join(GRAIN[name])} FROM dws.{a['table']})) "
                         f"AS key_cnt, (SELECT COUNT(*) FROM dws.{a['table']}) AS row_cnt")
        sql = f"SELECT COUNT(DISTINCT {', '.join(GRAIN[name])}) AS key_cnt, COUNT(*) AS row_cnt FROM dws.{a['table']}"
        e = ovc.make_check(d, "粒度键唯一吗（每行对应唯一的一个" + ("客户" if name == CUST else "业务对象") + "）",
                           sql, [t], fields=GRAIN[name], kind="唯一性", claim="key_cnt = row_cnt")
        ovc.judge(d, [e])
        assert d["data_evidence"]["checks"][0]["holds"] is True, name
        m = asset_manual(name, d)
        r = om.check_manual(m, d)
        assert r["status"] == "verified" and not r["gaps"] and not r["reminders"], (name, r)
        out[name] = (d, m, r)
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def write_manuals(assets, root):
    """把五张表的资产说明书写成资产目录的形状（root/<资产>/asset_manual.md|json|html），对象级技能就从这里读。"""
    for name, (d, m, r) in assets.items():
        base = Path(root) / name
        base.mkdir(parents=True, exist_ok=True)
        full = om.materialize(m, d)
        (base / "asset_manual.md").write_text(om.render_manual(m, d), encoding="utf-8")
        (base / "asset_manual.json").write_text(json.dumps(full, ensure_ascii=False, indent=2), encoding="utf-8")
        (base / "asset_manual.html").write_text(om.render_html(full), encoding="utf-8")
        (base / "summary.md").write_text(ov.render_dossier(d), encoding="utf-8")


def write_asset_files(assets):
    write_manuals(assets, OUT / "assets")


# ── 对象这一层：跨表的数据检查（真跑）──

def object_checks(con):
    """跨表的数据检查（真跑）。每一笔：类型、目的、SQL、主张、结论、结果。"""
    checks, n = [], [0]

    def add(kind, purpose, sql, claim):
        n[0] += 1
        t = run_sql(con, sql)
        holds = ovc.evaluate_claim(claim, t) if claim else None
        first = ", ".join(f"{k}={v}" for k, v in zip(t["columns"], t["rows"][0])) if t["rows"] else "（空）"
        checks.append({"id": f"O{n[0]:03d}", "kind": kind, "purpose": purpose, "sql": sql, "claim": claim,
                       "holds": holds, "result": first,
                       "values": {k: v for k, v in zip(t["columns"], t["rows"][0])} if t["rows"] else {}})
        return checks[-1]

    RI, CD = "引用完整性", "基数"
    add(RI, "机会点.客户号 → 客户.客户号：孤立记录数", "SELECT COUNT(*) AS orphan_cnt FROM dws.dwb_opp_info_d o LEFT JOIN dws.dim_customer c ON o.cust_id = c.cust_id WHERE c.cust_id IS NULL", "orphan_cnt = 0")
    add(RI, "方案.机会点编号 → 机会点.机会点编号：孤立记录数", "SELECT COUNT(*) AS orphan_cnt FROM dws.dwb_opp_plan_d p LEFT JOIN dws.dwb_opp_info_d o ON p.opp_id = o.opp_id WHERE o.opp_id IS NULL", "orphan_cnt = 0")
    add(RI, "预测.机会点编号 → 机会点.机会点编号：孤立记录数", "SELECT COUNT(*) AS orphan_cnt FROM dws.dwb_opp_fcst_m f LEFT JOIN dws.dwb_opp_info_d o ON f.opp_id = o.opp_id WHERE o.opp_id IS NULL", "orphan_cnt = 0")
    add(RI, "审批单.回写的机会点编号 → 机会点.机会点编号：孤立记录数（不含空值）", "SELECT COUNT(*) AS orphan_cnt FROM dws.dwb_opp_approval_d a LEFT JOIN dws.dwb_opp_info_d o ON a.opp_id = o.opp_id WHERE a.opp_id IS NOT NULL AND o.opp_id IS NULL", "orphan_cnt = 0")
    add(RI, "机会点.来源审批单号 → 审批单.审批单号：孤立记录数（不含空值），并统计来源审批单号为空的机会点", "SELECT SUM(CASE WHEN o.apply_no IS NOT NULL AND a.apply_no IS NULL THEN 1 ELSE 0 END) AS orphan_cnt, SUM(CASE WHEN o.apply_no IS NULL THEN 1 ELSE 0 END) AS blank_cnt FROM dws.dwb_opp_info_d o LEFT JOIN dws.dwb_opp_approval_d a ON o.apply_no = a.apply_no", "orphan_cnt = 0")
    add(CD, "转化为多个机会点的审批单数量", "SELECT COUNT(*) AS multi_cnt FROM (SELECT apply_no FROM dws.dwb_opp_info_d WHERE apply_no IS NOT NULL GROUP BY apply_no HAVING COUNT(*) > 1) t", "multi_cnt > 0")
    add("冗余一致性", "方案.客户号 与 机会点当前客户号 的不一致行数", "SELECT SUM(CASE WHEN p.cust_id <> o.cust_id THEN 1 ELSE 0 END) AS diff_cnt, COUNT(*) AS row_cnt FROM dws.dwb_opp_plan_d p JOIN dws.dwb_opp_info_d o ON p.opp_id = o.opp_id", "diff_cnt = 0")
    add(CD, "每个机会点平均的方案数、预测行数", "SELECT ROUND((SELECT COUNT(*) FROM dws.dwb_opp_plan_d) * 1.0 / (SELECT COUNT(DISTINCT opp_id) FROM dws.dwb_opp_plan_d), 2) AS plans_per_opp, ROUND((SELECT COUNT(*) FROM dws.dwb_opp_fcst_m WHERE opp_id IN (SELECT opp_id FROM dws.dwb_opp_info_d)) * 1.0 / (SELECT COUNT(DISTINCT opp_id) FROM dws.dwb_opp_fcst_m WHERE opp_id IN (SELECT opp_id FROM dws.dwb_opp_info_d)), 2) AS fcst_rows_per_opp", "")
    add(CD, "每个机会点都有方案吗：没有方案的机会点数", "SELECT COUNT(*) AS no_plan_cnt FROM dws.dwb_opp_info_d o WHERE NOT EXISTS (SELECT 1 FROM dws.dwb_opp_plan_d p WHERE p.opp_id = o.opp_id)", "no_plan_cnt = 0")
    add(CD, "每个机会点都有预测吗：没有预测的机会点数", "SELECT COUNT(*) AS no_fcst_cnt FROM dws.dwb_opp_info_d o WHERE NOT EXISTS (SELECT 1 FROM dws.dwb_opp_fcst_m f WHERE f.opp_id = o.opp_id)", "no_fcst_cnt = 0")
    return checks


# ── 对象语义模型（我充当模型写的参考，按本体的方式组织）──

def _fam(assets, asset, name):
    return next(g["id"] for g in assets[asset][1]["catalog"]["groups"] if g["name"] == name)


def _origin(assets, asset, col):
    return sorted({f"{p['table']}.{p['field']}" for f in assets[asset][0]["fields"] if f["name"] == col
                   for p in f["physical_sources"]})


def _rel(assets, asset):
    return [ov.relation_text(r) for r in assets[asset][0]["relations"]]


def object_model(assets, checks, con):
    """对象语义模型。关系类型（kind）不设枚举，由模型按业务自行命名；视图按关键词选线型，认不出的按关联画。"""
    ck = {c["id"]: c for c in checks}
    one = lambda sql: run_sql(con, sql)["rows"][0][0]  # noqa: E731
    n_opp = one("SELECT COUNT(*) FROM dws.dwb_opp_info_d")
    n_from = one("SELECT COUNT(*) FROM dws.dwb_opp_info_d WHERE apply_no IS NOT NULL")
    n_direct = n_opp - n_from
    n_split = ck["O006"]["values"]["multi_cnt"]
    n_stale = ck["O007"]["values"]["diff_cnt"]
    n_transferred = one("SELECT COUNT(*) FROM (SELECT o.opp_id FROM dws.dwb_opp_info_d o JOIN dws.dwb_opp_plan_d p "
                        "ON p.opp_id = o.opp_id WHERE p.cust_id <> o.cust_id GROUP BY o.opp_id) t")
    n_orphan = ck["O003"]["values"]["orphan_cnt"]
    plans_per = ck["O008"]["values"]["plans_per_opp"]
    fcst_per = ck["O008"]["values"]["fcst_rows_per_opp"]
    n_no_plan = ck["O009"]["values"]["no_plan_cnt"]
    n_no_fcst = ck["O010"]["values"]["no_fcst_cnt"]
    st = {n: v[2]["status"] for n, v in assets.items()}

    def col(asset, column):
        return {"asset": asset, "column": column}

    def src(asset, family, column):
        return {"asset": asset, "family": _fam(assets, asset, family), "column": column}

    def ev_etl(asset):
        return {"level": "ETL 加工中已关联", "text": f"{asset} 的加工逻辑：{_rel(assets, asset)[0]}"}

    def ev_lineage(a, b, note):
        return {"level": "血缘同源", "text": f"两列物理来源不同（{a[0]}.{a[1]} ← {'、'.join(_origin(assets, *a))}；"
                                             f"{b[0]}.{b[1]} ← {'、'.join(_origin(assets, *b))}）：{note}"}

    def ev_data(cid, text):
        return {"level": "数据检查", "text": f"{cid} {text}"}

    def ev_static(asset, column):
        return {"level": "静态事实", "text": f"{asset}.{column} 全链路直取自 {'、'.join(_origin(assets, asset, column))}"}

    properties = [
        {"name": "基本信息", "items": [
            {"name": "机会点名称", "source": src(INFO, "基本信息", "opp_name"),
             "copies": [{"asset": PLAN, "family": _fam(assets, PLAN, "引用副本"), "note": "与主数据源血缘同源"}]},
            {"name": "产品代码", "source": src(INFO, "基本信息", "prod_code"), "copies": []},
            {"name": "预计成交日期", "source": src(INFO, "基本信息", "expect_date"), "copies": []}]},
        {"name": "金额", "items": [
            {"name": "机会点金额", "source": src(INFO, "机会点金额", "opp_amt"),
             "measure": "可跨机会点求和；同一机会点跨数据日期不可累加（各日期均为全量快照）", "copies": []}]},
        {"name": "阶段与结果", "items": [
            {"name": "阶段", "source": src(INFO, "阶段与状态", "stage_name"), "copies": []},
            {"name": "结果", "source": src(INFO, "阶段与状态", "status_name"), "copies": []}]},
    ]
    parts = [
        {"name": "方案", "kind": "明细", "source": PLAN, "grain": "每个方案一行",
         "key": ["plan_id"], "attach_key": ["opp_id"], "cardinality": "1:N", "per_object": f"平均 {plans_per} 个",
         "properties": [
             {"name": "方案名称", "source": src(PLAN, "方案内容", "plan_name")},
             {"name": "方案版本", "source": src(PLAN, "方案内容", "plan_ver")},
             {"name": "生效日期", "source": src(PLAN, "方案内容", "eff_date")},
             {"name": "方案金额", "source": src(PLAN, "方案金额", "plan_amt"), "measure": "可跨方案求和；同一方案跨数据日期不可累加"},
             {"name": "方案状态", "source": src(PLAN, "方案状态", "plan_status_name"),
              "values": ["草稿", "已提交", "已确认"], "flow": "草稿 → 已提交 → 已确认"}],
         "carried_copies": [{"asset": PLAN, "columns": ["opp_name", "cust_id"],
                             "note": "方案表另含机会点名称与客户号两份冗余列；其中客户号为失效副本，见关系「属于客户」"}]},
        {"name": "预测", "kind": "度量", "source": FCST, "grain": "每个机会点每月一行",
         "key": ["opp_id", "fcst_month"], "attach_key": ["opp_id"], "cardinality": "1:N",
         "per_object": f"每个机会点 {fcst_per} 行", 
         "properties": [
             {"name": "预测金额", "source": src(FCST, "预测度量", "fcst_amt"), "measure": "可跨机会点、跨月份求和；同一机会点同一月份跨数据日期不可累加"},
             {"name": "预测数量", "source": src(FCST, "预测度量", "fcst_qty"), "measure": "可跨机会点、跨月份求和"},
             {"name": "预测版本", "source": src(FCST, "预测版本", "fcst_version")},
             {"name": "预测日期", "source": src(FCST, "预测版本", "fcst_date")}],
         "carried_copies": []},
    ]
    relations = [
        {"kind": "组合", "name": "包含方案", "from": "机会点", "to": "方案", "multiplicity": {"from": "1", "to": "0..N"},
         "keys": [{"from": col(INFO, "opp_id"), "to": col(PLAN, "opp_id"), "reliable": True}],
         "evidence": [ev_etl(PLAN), ev_data("O002", f"每个方案都能关联到机会点（{ck['O002']['result']}），成立"),
                      ev_data("O008", f"平均每个机会点 {plans_per} 个方案"),
                      ev_data("O009", f"每个机会点都有方案：不成立，{n_no_plan} 个机会点没有方案")],
         "checks": ["O002", "O008", "O009"], "verified": "data",
         "notes": [f"并非每个机会点都有方案：{n_no_plan} 个没有"]},
        {"kind": "组合", "name": "包含预测", "from": "机会点", "to": "预测", "multiplicity": {"from": "0..1", "to": "0..N"},
         "keys": [{"from": col(INFO, "opp_id"), "to": col(FCST, "opp_id"), "reliable": True}],
         "evidence": [ev_lineage((FCST, "opp_id"), (INFO, "opp_id"), "ETL 加工中无关联，仅凭同名不足以认定"),
                      ev_data("O003", f"每条预测都能关联到机会点：不成立，{n_orphan} 条孤立记录"),
                      ev_data("O008", f"有预测的机会点平均 {fcst_per} 行"),
                      ev_data("O010", f"每个机会点都有预测：不成立，{n_no_fcst} 个机会点没有预测")],
         "checks": ["O003", "O008", "O010"], "verified": "data_warn", "warn": f"{n_orphan} 条孤立记录",
         "notes": [f"预测表存在 {n_orphan} 行无法关联到机会点的记录（疑为已删除机会点的遗留预测）"]},
        {"kind": "来源", "name": "来源于审批单", "from": "机会点", "to": "审批单", "multiplicity": {"from": "0..N", "to": "0..1"},
         "produced_by": "审批通过并转化",
         "keys": [{"from": col(INFO, "apply_no"), "to": col(APPL, "apply_no"), "reliable": True},
                  {"from": col(INFO, "opp_id"), "to": col(APPL, "opp_id"), "reliable": False, "issue": "回写仅记首个",
                   "note": f"审批表回写仅记录首个机会点：{n_split} 张审批单各拆分为 2 个，其余会遗漏"}],
         "evidence": [ev_lineage((INFO, "apply_no"), (APPL, "apply_no"), "审批通过后由审批表回写，机会点记录来源单号"),
                      ev_data("O004", f"回写编号均可关联（{ck['O004']['result']}），成立"),
                      ev_data("O005", f"来源单号均可关联（orphan_cnt={ck['O005']['values']['orphan_cnt']}），成立；"
                                      f"apply_no 为空 {n_direct} 个"),
                      ev_data("O006", f"拆分为多个机会点的审批单 {n_split} 张")],
         "checks": ["O004", "O005", "O006"], "verified": "data",
         "notes": [f"审批转化 {n_from} 个，直接创建 {n_direct} 个"]},
        {"kind": "关联", "name": "属于客户", "from": "机会点", "to": "客户", "multiplicity": {"from": "0..N", "to": "1"},
         "changed_by": "客户转派",
         "keys": [{"from": col(INFO, "cust_id"), "to": col(CUST, "cust_id"), "reliable": True},
                  {"from": col(PLAN, "cust_id"), "to": col(CUST, "cust_id"), "reliable": False, "issue": "副本已过期",
                   "note": f"方案表的客户号为创建方案时的冗余列：{n_stale} 行与机会点当前客户不一致"}],
         "evidence": [ev_etl(INFO),
                      ev_lineage((PLAN, "cust_id"), (INFO, "cust_id"), "方案表的客户号为创建方案时的冗余列"),
                      ev_data("O001", f"孤立机会点 {ck['O001']['result']}，成立"),
                      ev_data("O007", f"冗余列与当前值不一致 {n_stale} 行，不成立")],
         "checks": ["O001", "O007"], "verified": "data",
         "notes": [f"{n_transferred} 个机会点发生过客户转派；其在方案表中的冗余客户号仍为转派前的值"]},
        {"kind": "关联", "name": "针对产品", "from": "机会点", "to": "产品", "multiplicity": {"from": "0..N", "to": "1"},
         "keys": [{"from": col(INFO, "prod_code")}],
         "target": {"known": False, "note": "本次输入未包含产品对象的数据源，仅有产品代码"},
         "evidence": [ev_static(INFO, "prod_code")], "checks": [], "verified": "static", "notes": []},
        {"kind": "关联", "name": "由客户经理负责", "from": "机会点", "to": "客户经理", "multiplicity": {"from": "0..N", "to": "1"},
         "keys": [{"from": col(INFO, "manager_id")}],
         "target": {"known": False, "note": "本次输入未包含客户经理对象的数据源，仅有编号"},
         "evidence": [ev_static(INFO, "manager_id")], "checks": [], "verified": "static", "notes": []},
    ]
    actions = [
        {"name": "审批通过并转化", "acts_on": "机会点", "effect": "创建对象，并建立关系「来源于审批单」",
         "recorded_in": [{"asset": APPL, "columns": ["approve_status_name", "approve_date", "opp_id"]},
                         {"asset": INFO, "columns": ["apply_no"]}],
         "basis": "事件记录", "checks": ["O004", "O006"],
         "notes": [f"一张审批单可拆分为多个机会点（{n_split} 张各 2 个）；审批表仅回写首个"]},
        {"name": "直接创建", "acts_on": "机会点", "effect": "创建对象；无来源审批单",
         "recorded_in": [{"asset": INFO, "columns": ["apply_no"]}], "basis": "状态快照", "checks": ["O005"],
         "notes": [f"无独立记录列；以 apply_no 为空识别，共 {n_direct} 个"]},
        {"name": "阶段推进", "acts_on": "机会点", "effect": "变更属性「阶段」",
         "recorded_in": [{"asset": INFO, "columns": ["stage_code", "stage_name"]}], "basis": "状态快照", "checks": [],
         "notes": ["无历史流水：无法追溯推进时间"]},
        {"name": "赢单 / 输单", "acts_on": "机会点", "effect": "变更属性「结果」",
         "recorded_in": [{"asset": INFO, "columns": ["status_name"]}], "basis": "状态快照", "checks": [], "notes": []},
        {"name": "客户转派", "acts_on": "机会点", "effect": "变更所属客户",
         "recorded_in": [{"asset": INFO, "columns": ["cust_id"]}], "basis": "数据推断", "checks": ["O007"],
         "notes": [f"无直接记录；由方案表冗余客户号与机会点当前客户号的不一致推断：{n_transferred} 个机会点发生转派，"
                   f"其 {n_stale} 个方案的冗余客户号未同步"]},
        {"name": "方案创建 / 提交 / 确认", "acts_on": "方案", "effect": "变更属性「方案状态」",
         "recorded_in": [{"asset": PLAN, "columns": ["plan_status_name"]}], "basis": "状态快照", "checks": [], "notes": []},
        {"name": "预测更新", "acts_on": "预测", "effect": "产生新版本的预测",
         "recorded_in": [{"asset": FCST, "columns": ["fcst_version", "fcst_date"]}], "basis": "状态快照", "checks": [], "notes": []},
    ]

    def feeds(asset):
        """这张表映射到模型的哪些部分（由模型各处的引用算出，不手写）。"""
        rels = [r["name"] for r in relations if any(k["from"]["asset"] == asset or (k.get("to") or {}).get("asset") == asset
                                                   for k in r["keys"])]
        acts = [a["name"] for a in actions if any(x["asset"] == asset for x in a["recorded_in"])]
        return {"object": ["定义", "状态", "分类"] if asset == INFO else [],
                "properties": sum(1 for g in properties for it in g["items"] if it["source"]["asset"] == asset),
                "parts": [p["name"] for p in parts if p["source"] == asset],
                "relations": rels, "actions": acts}

    sources = []
    for asset, role, anchor, unique, tb, grain in [
            (INFO, "主数据源", ["opp_id"], True, "日快照，每日重写当日分区", "每个机会点一行"),
            (PLAN, "组成部分的数据源", ["opp_id"], False, "日快照，每日重写当日分区", "每个方案一行"),
            (FCST, "组成部分的数据源", ["opp_id"], False, "日快照，每日重写当日分区", "每个机会点每月一行"),
            (APPL, "关联对象的数据源", ["apply_no"], True, "日快照，每日重写当日分区", "每张审批单一行"),
            (CUST, "关联对象的数据源", ["cust_id"], True, "当前态（MERGE，无历史）", "每个客户一行")]:
        sources.append({"asset": asset, "role": role, "feeds": feeds(asset), "anchor": anchor, "anchor_unique": unique,
                        "time_basis": tb, "grain": grain, "manual_status": st[asset]})

    return {
        "schema_version": "0.3",
        "object": {
            "name": "机会点",
            "source": INFO,
            "grain": "每个机会点一行",
            "definition": "一个可能成交的销售机会：归属于一个客户、针对一个产品、具有金额与所处阶段；由审批单转化或直接创建，并关联方案与预测。",
            "key": {"name": "机会点编号", "column": "opp_id"},
            "identity_in": [
                {"asset": INFO, "columns": ["opp_id"], "unique": True, "how": "对象的主数据源：一行对应一个机会点"},
                {"asset": PLAN, "columns": ["opp_id"], "unique": False, "how": "外键：每个方案引用所属机会点"},
                {"asset": FCST, "columns": ["opp_id"], "unique": False, "how": "外键：每个机会点按月一行"},
                {"asset": APPL, "columns": ["opp_id"], "unique": True, "how": "审批通过后回写；仅记录首个，未通过的为空"}],
            "state": [
                {"name": "阶段", "asset": INFO, "column": "stage_name", "code_column": "stage_code",
                 "values": ["初步接触", "需求确认", "方案报价", "商务谈判"],
                 "flow": "初步接触 → 需求确认 → 方案报价 → 商务谈判", "note": "单向顺序推进（代码 10 → 40）",
                 "evidence": ["DWB_OPP_INFO_D：stage_code 的 CASE 映射"]},
                {"name": "结果", "asset": INFO, "column": "status_name", "values": ["进行中", "已赢", "已输"],
                 "flow": "进行中 → 已赢 | 已输", "note": "终态二选一",
                 "evidence": ["DWB_OPP_INFO_D：status 的 CASE 映射"]}],
            "classifications": [
                {"name": "创建方式", "by": col(INFO, "apply_no"),
                 "values": [{"value": "审批转化", "count": n_from}, {"value": "直接创建", "count": n_direct}],
                 "evidence": [f"O005：apply_no 为空（直接创建）{n_direct} 个"]}],
            "time_basis": "日快照（data_date）：每日保留全部机会点的当前状态",
            "count": n_opp,
            "evidence": ["DWB_OPP_INFO_D 的资产说明书：主体为「机会点」，粒度键 (opp_id, data_date)",
                         "审批通过后转化为机会点（审批表回写 opp_id，机会点记录 apply_no）",
                         "方案、预测均以 opp_id 与机会点关联"],
        },
        "properties": properties,
        "parts": parts,
        "relations": relations,
        "actions": actions,
        "sources": sources,
        "checks": checks,
        "issues": [
            {"kind": "引用悬空", "text": f"预测表有 {n_orphan} 行无法关联到机会点（疑为已删除机会点的遗留预测）",
             "affects": ["包含预测"], "evidence": [f"O003：orphan_cnt={n_orphan}"]},
            {"kind": "冗余副本失效", "text": f"方案表的客户号为创建方案时的冗余列，{n_stale} 行与机会点当前客户号不一致"
                                       f"（涉及 {n_transferred} 个发生转派的机会点）",
             "affects": ["属于客户", "客户转派"], "evidence": [f"O007：diff_cnt={n_stale}"]},
            {"kind": "回写不完整", "text": f"审批表回写的机会点编号仅记录首个，{n_split} 张审批单各拆分为 2 个机会点",
             "affects": ["来源于审批单", "审批通过并转化"], "evidence": [f"O006：multi_cnt={n_split}"]},
        ],
        "notes": [
            "本层只描述关系与动作，不保存取数路径；路径在提问时基于关系即时推导。",
            "关系的证据分为：ETL 加工中已关联 > 血缘同源 > 仅同名并经数据验证。",
            "一条关系可包含多组关联键：有效键可用于取数，失效键标注原因。",
            "多数动作仅保留当前状态、无历史流水；「客户转派」为数据推断。",
            "产品、客户经理两个关联对象在本次输入中没有数据源，仅记录代码。",
            "预测表与审批表之间不存在可直接关联的字段，需经机会点信息表连通。",
        ],
    }


def main():
    con = make_db()
    assets = build_assets(con)
    OUT.mkdir(parents=True, exist_ok=True)
    write_asset_files(assets)
    checks = object_checks(con)
    model = object_model(assets, checks, con)
    (OUT / "object_model.json").write_text(json.dumps(model, ensure_ascii=False, indent=2), encoding="utf-8")
    drill = {}
    for name, (d, m, r) in assets.items():
        full = om.materialize(m, d)
        by = {c["id"]: c for c in full["catalog"]["columns"]}
        drill[name] = {"status": full["status"], "row": m["row"]["one_sentence"],
                       "families": [{"id": g["id"], "name": g["name"], "role": g["role"], "meaning": g["meaning"],
                                     "columns": [{"id": c["id"], "name": c["name"], "comment": c["comment"], "type": c["type"],
                                                  "lineage": c["lineage_kind"],
                                                  "origin": [f"{p['table']}.{p['field']}" for p in c["origin"]]}
                                                 for i in g["fields"] for c in [by.get(i)] if c]}
                                    for g in m["catalog"]["groups"]]}
    tpl = (HERE / "object_model_view.html").read_text(encoding="utf-8")
    payload = json.dumps({"model": model, "assets": drill}, ensure_ascii=False).replace("</", "<\\/")
    (OUT / "object_model.html").write_text(tpl.replace("__PAYLOAD__", payload), encoding="utf-8")
    print(f"样例已生成: {OUT}")
    print("  检查:", [(c["id"], c["holds"]) for c in checks])
    print("  关系:", [(r["kind"], r["name"], r["verified"]) for r in model["relations"]], "动作:", len(model["actions"]))


if __name__ == "__main__":
    main()
