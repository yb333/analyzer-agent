#!/usr/bin/env python3
"""生成"机会点"对象语义模型的样例（纸面样例，不是技能）。

    python3 tests/fixtures/object_level/_build_sample.py

做的事：
  1. 五张合成资产各过一遍真实引擎（落知识草稿），各写一份资产说明书（_reference_manuals：我充当模型），
     粒度键检查在 sqlite 假库上真跑 → 状态已验证
  2. 对象语义模型（object_model：我充当模型，按本体的方式组织）：定义（身份、状态、分类）/ 属性 / 组成部分 /
     关系（关联、包含、来源——证据取自引擎的真实产出，跨表检查真跑）/ 动作（对象上发生的事，记录在哪）/
     数据来源（映射到资产）。只存关系不存取数路径，路径在提问时从关系里现算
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


def write_asset_files(assets):
    for name, (d, m, r) in assets.items():
        base = OUT / "assets" / name
        base.mkdir(parents=True, exist_ok=True)
        (base / "asset_manual.md").write_text(om.render_manual(m, d), encoding="utf-8")
        (base / "asset_manual.json").write_text(json.dumps(om.materialize(m, d), ensure_ascii=False, indent=2), encoding="utf-8")
        (base / "summary.md").write_text(ov.render_dossier(d), encoding="utf-8")


# ── 对象这一层：跨表的数据检查（真跑）──

def object_checks(con):
    checks, n = [], [0]

    def add(purpose, sql, claim, kind="引用完整性", fields=None):
        n[0] += 1
        t = run_sql(con, sql)
        holds = ovc.evaluate_claim(claim, t) if claim else None
        first = ", ".join(f"{k}={v}" for k, v in zip(t["columns"], t["rows"][0])) if t["rows"] else "（空）"
        checks.append({"id": f"O{n[0]:03d}", "kind": kind, "purpose": purpose, "sql": sql, "claim": claim,
                       "holds": holds, "result": first,
                       "values": {k: v for k, v in zip(t["columns"], t["rows"][0])} if t["rows"] else {}})
        return checks[-1]

    add("机会点的客户号都能在客户维表里找到吗", f"SELECT COUNT(*) AS orphan_cnt FROM dws.dwb_opp_info_d o LEFT JOIN dws.dim_customer c ON o.cust_id = c.cust_id WHERE c.cust_id IS NULL", "orphan_cnt = 0")
    add("方案挂的机会点编号都能在机会点信息里找到吗", f"SELECT COUNT(*) AS orphan_cnt FROM dws.dwb_opp_plan_d p LEFT JOIN dws.dwb_opp_info_d o ON p.opp_id = o.opp_id WHERE o.opp_id IS NULL", "orphan_cnt = 0")
    add("预测挂的机会点编号都能在机会点信息里找到吗", f"SELECT COUNT(*) AS orphan_cnt FROM dws.dwb_opp_fcst_m f LEFT JOIN dws.dwb_opp_info_d o ON f.opp_id = o.opp_id WHERE o.opp_id IS NULL", "orphan_cnt = 0")
    add("审批单回写的机会点编号都能在机会点信息里找到吗", f"SELECT COUNT(*) AS orphan_cnt FROM dws.dwb_opp_approval_d a LEFT JOIN dws.dwb_opp_info_d o ON a.opp_id = o.opp_id WHERE a.opp_id IS NOT NULL AND o.opp_id IS NULL", "orphan_cnt = 0")
    add("机会点的来源审批单号（非空的）都能在审批表里找到吗", "SELECT SUM(CASE WHEN o.apply_no IS NOT NULL AND a.apply_no IS NULL THEN 1 ELSE 0 END) AS orphan_cnt, SUM(CASE WHEN o.apply_no IS NULL THEN 1 ELSE 0 END) AS blank_cnt FROM dws.dwb_opp_info_d o LEFT JOIN dws.dwb_opp_approval_d a ON o.apply_no = a.apply_no", "orphan_cnt = 0")
    add("有没有一张审批单转成多个机会点的（回写只记第一个）", "SELECT COUNT(*) AS multi_cnt FROM (SELECT apply_no FROM dws.dwb_opp_info_d WHERE apply_no IS NOT NULL GROUP BY apply_no HAVING COUNT(*) > 1) t", "multi_cnt > 0", kind="基数")
    add("近路检查：方案表的客户号与机会点当前的客户号一致吗", f"SELECT SUM(CASE WHEN p.cust_id <> o.cust_id THEN 1 ELSE 0 END) AS diff_cnt, COUNT(*) AS row_cnt FROM dws.dwb_opp_plan_d p JOIN dws.dwb_opp_info_d o ON p.opp_id = o.opp_id", "diff_cnt = 0", kind="副本一致性")
    add("一个机会点名下平均有几个方案、几行预测（基数）", "SELECT ROUND((SELECT COUNT(*) FROM dws.dwb_opp_plan_d) * 1.0 / (SELECT COUNT(DISTINCT opp_id) FROM dws.dwb_opp_plan_d), 2) AS plans_per_opp, ROUND((SELECT COUNT(*) FROM dws.dwb_opp_fcst_m WHERE opp_id IN (SELECT opp_id FROM dws.dwb_opp_info_d)) * 1.0 / (SELECT COUNT(DISTINCT opp_id) FROM dws.dwb_opp_fcst_m WHERE opp_id IN (SELECT opp_id FROM dws.dwb_opp_info_d)), 2) AS fcst_rows_per_opp", "", kind="基数")
    return checks


# ── 对象语义模型（我充当模型写的参考，按本体的方式组织）──

def _fid(assets, asset, col):
    return next(f["id"] for f in assets[asset][0]["fields"] if f["name"] == col)


def _fam(assets, asset, name):
    return next(g["id"] for g in assets[asset][1]["catalog"]["groups"] if g["name"] == name)


def _origin(assets, asset, col):
    return sorted({f"{p['table']}.{p['field']}" for f in assets[asset][0]["fields"] if f["name"] == col
                   for p in f["physical_sources"]})


def _rel(assets, asset):
    return [ov.relation_text(r) for r in assets[asset][0]["relations"]]


def object_model(assets, checks, con):
    ck = {c["id"]: c for c in checks}
    one = lambda sql: run_sql(con, sql)["rows"][0][0]  # noqa: E731
    n_opp = one("SELECT COUNT(*) FROM dws.dwb_opp_info_d")
    n_from = one("SELECT COUNT(*) FROM dws.dwb_opp_info_d WHERE apply_no IS NOT NULL")
    n_direct = n_opp - n_from
    n_split = ck["O006"]["values"]["multi_cnt"]
    n_transferred = one("SELECT COUNT(*) FROM (SELECT o.opp_id FROM dws.dwb_opp_info_d o JOIN dws.dwb_opp_plan_d p "
                        "ON p.opp_id = o.opp_id WHERE p.cust_id <> o.cust_id GROUP BY o.opp_id) t")
    n_stale = ck["O007"]["values"]["diff_cnt"]
    st = {n: v[2]["status"] for n, v in assets.items()}

    def col(asset, column, **extra):
        return {"asset": asset, "column": column, **extra}

    def src(asset, family, column, **extra):
        return {"asset": asset, "family": _fam(assets, asset, family), "column": column, **extra}

    def ev_sql(asset, note="的加工 SQL 里就这么关联"):
        return {"level": "加工里就这么连", "text": f"{asset} {note}：{_rel(assets, asset)[0]}"}

    def ev_same(a_col, b_col, note):
        return {"level": "同名", "text": f"两列都叫 {a_col[1]}，物理来源不同（{a_col[0]} 来自 {'、'.join(_origin(assets, *a_col))}，"
                                         f"{b_col[0]} 来自 {'、'.join(_origin(assets, *b_col))}）——{note}"}

    def ev_data(cid, text):
        return {"level": "数据", "text": f"{cid}：{text}"}

    customer = col(CUST, "cust_id", object="客户")
    m = {
        "schema_version": "0.2",
        "object": {
            "name": "机会点",
            "definition": "一个可能成交的销售机会：属于某个客户、针对某个产品、有金额、有阶段；由审批单转来或直接创建，名下挂着方案和预测。",
            "key": {"name": "机会点编号", "column": "opp_id"},
            "identity_in": [
                {"asset": INFO, "columns": ["opp_id"], "unique": True, "how": "对象就定义在这张表上：一行一个机会点"},
                {"asset": PLAN, "columns": ["opp_id"], "unique": False, "how": "每个方案带着所属机会点的编号"},
                {"asset": FCST, "columns": ["opp_id"], "unique": False, "how": "每个机会点每月一行预测"},
                {"asset": APPL, "columns": ["opp_id"], "unique": True, "how": "审批通过后回写；只记第一个，审批中、驳回的为空"}],
            "state": [
                {"name": "阶段", "asset": INFO, "column": "stage_name", "code_column": "stage_code",
                 "values": ["初步接触", "需求确认", "方案报价", "商务谈判"], "flow": "按顺序推进（代码 10 → 40）",
                 "evidence": ["机会点信息日表：表达式里的 CASE 翻译"]},
                {"name": "结果", "asset": INFO, "column": "status_name",
                 "values": ["进行中", "已赢", "已输"], "flow": "进行中 → 已赢 / 已输",
                 "evidence": ["机会点信息日表：表达式里的 CASE 翻译"]}],
            "classifications": [
                {"name": "按来源", "by": col(INFO, "apply_no"),
                 "values": [{"value": "审批转来", "count": n_from}, {"value": "直接创建", "count": n_direct}],
                 "evidence": [f"O005：来源审批单号为空（直接创建）的 {n_direct} 个"]}],
            "time_basis": "每日快照（data_date）：每天留一份全部机会点的当前状态",
            "count": n_opp,
            "evidence": [f"{INFO} 的资产说明书：关于「机会点」，粒度键 (opp_id, data_date)",
                         "审批通过才转成机会点（审批表回写机会点编号，机会点记来源审批单号）",
                         "方案、预测都以机会点编号挂接"],
        },
        "properties": [
            {"name": "基本信息", "items": [
                {"name": "机会点名称", "source": src(INFO, "基本信息", "opp_name"),
                 "copies": [{"asset": PLAN, "family": _fam(assets, PLAN, "借来的"), "note": "与主表同源，可以用"}]},
                {"name": "产品代码", "source": src(INFO, "基本信息", "prod_code"), "copies": []},
                {"name": "预计成交日期", "source": src(INFO, "基本信息", "expect_date"), "copies": []}]},
            {"name": "金额", "items": [
                {"name": "机会点金额", "source": src(INFO, "机会点金额", "opp_amt"),
                 "measure": "跨机会点可加；同一机会点跨数据日期不可加（每日都是全量快照）", "copies": []}]},
            {"name": "阶段与结果", "items": [
                {"name": "阶段", "source": src(INFO, "阶段与状态", "stage_name"), "copies": []},
                {"name": "结果", "source": src(INFO, "阶段与状态", "status_name"), "copies": []}]},
        ],
        "parts": [
            {"name": "方案", "kind": "明细", "attach_via": "R01", "key": ["plan_id"], "attach_key": ["opp_id"],
             "cardinality": "1:N", "per_object": f"平均 {ck['O008']['values']['plans_per_opp']} 个",
             "source": PLAN,
             "properties": [
                 {"name": "方案名称", "source": src(PLAN, "方案内容", "plan_name")},
                 {"name": "方案版本", "source": src(PLAN, "方案内容", "plan_ver")},
                 {"name": "生效日期", "source": src(PLAN, "方案内容", "eff_date")},
                 {"name": "方案金额", "source": src(PLAN, "方案金额", "plan_amt"), "measure": "跨方案可加；同一方案跨数据日期不可加"},
                 {"name": "方案状态", "source": src(PLAN, "方案状态", "plan_status_name"), "values": ["草稿", "已提交", "已确认"]}],
             "carried_copies": [{"asset": PLAN, "columns": ["opp_name", "cust_id"],
                                 "note": "方案表还带着机会点名称和客户号两份副本；客户号不可靠，见 R04"}]},
            {"name": "预测", "kind": "度量", "attach_via": "R02", "key": ["opp_id", "fcst_month"], "attach_key": ["opp_id"],
             "cardinality": "1:N", "per_object": "每个机会点 6 行（每月一行）", "source": FCST,
             "properties": [
                 {"name": "预测金额", "source": src(FCST, "预测度量", "fcst_amt"), "measure": "跨机会点、跨月份可加；同一机会点同一月份跨数据日期不可加"},
                 {"name": "预测数量", "source": src(FCST, "预测度量", "fcst_qty"), "measure": "跨机会点、跨月份可加"},
                 {"name": "预测版本", "source": src(FCST, "预测版本", "fcst_version")},
                 {"name": "预测日期", "source": src(FCST, "预测版本", "fcst_date")}],
             "carried_copies": []},
        ],
        "relations": [
            {"id": "R01", "kind": "包含", "name": "机会点名下有方案", "from": "机会点", "to": "方案", "cardinality": "1:N",
             "keys": [{"from": col(PLAN, "opp_id"), "to": col(INFO, "opp_id"), "reliable": True}],
             "evidence": [ev_sql(PLAN), ev_data("O002", f"挂不到机会点的方案 {ck['O002']['result']}（成立）")],
             "checks": ["O002"], "verified": "data", "notes": []},
            {"id": "R02", "kind": "包含", "name": "机会点名下有预测（按月）", "from": "机会点", "to": "预测", "cardinality": "1:N",
             "keys": [{"from": col(FCST, "opp_id"), "to": col(INFO, "opp_id"), "reliable": True}],
             "evidence": [ev_same((FCST, "opp_id"), (INFO, "opp_id"), "加工里没有关联，只凭名字不能认定"),
                          ev_data("O003", f"挂不到机会点的预测 {ck['O003']['result']}（不成立）")],
             "checks": ["O003", "O008"], "verified": "data_warn",
             "notes": ["预测表里有 3 行挂不到机会点（已删除机会点的预测没清掉）"]},
            {"id": "R03", "kind": "来源", "name": "机会点由审批单转来", "from": "机会点", "to": "审批单",
             "cardinality": "N:1（至多一张；直接创建的没有）", "produced_by": "A01",
             "keys": [{"from": col(INFO, "apply_no"), "to": col(APPL, "apply_no"), "reliable": True},
                      {"from": col(APPL, "opp_id"), "to": col(INFO, "opp_id"), "reliable": False,
                       "note": f"审批表回写的机会点编号只记第一个：{n_split} 张审批单各拆成 2 个机会点，会漏"}],
             "evidence": [ev_same((INFO, "apply_no"), (APPL, "apply_no"), "审批通过后由审批单回写、机会点记来源单号"),
                          ev_data("O004", f"回写的编号都找得到（{ck['O004']['result']}）"),
                          ev_data("O005", f"来源审批单号都找得到（orphan_cnt={ck['O005']['values']['orphan_cnt']}）；"
                                          f"另有 {n_direct} 个机会点是直接创建的"),
                          ev_data("O006", f"转成多个机会点的审批单 {ck['O006']['result'].split('=')[1]} 张")],
             "checks": ["O004", "O005", "O006"], "verified": "data",
             "notes": [f"{n_from} 个来自审批单，{n_direct} 个直接创建"]},
            {"id": "R04", "kind": "关联", "name": "机会点属于客户", "from": "机会点", "to": "客户", "cardinality": "N:1",
             "changed_by": "A05",
             "keys": [{"from": col(INFO, "cust_id"), "to": customer, "reliable": True},
                      {"from": col(PLAN, "cust_id"), "to": col(CUST, "cust_id"), "reliable": False,
                       "note": f"方案表自带的客户号是建方案时的副本：{n_stale} 行与机会点当前客户不一致"}],
             "evidence": [ev_sql(INFO),
                          ev_same((PLAN, "cust_id"), (INFO, "cust_id"), "方案表那份是建方案时记下的副本"),
                          ev_data("O001", f"找不到客户的机会点 {ck['O001']['result']}（成立）"),
                          ev_data("O007", f"副本与机会点当前客户号不一致的方案 {ck['O007']['result'].split(',')[0]}（不成立）")],
             "checks": ["O001", "O007"], "verified": "data",
             "notes": [f"{n_transferred} 个机会点转派过客户；它们的方案在方案表里还挂在旧客户名下"]},
            {"id": "R05", "kind": "关联", "name": "机会点针对产品", "from": "机会点", "to": "产品", "cardinality": "N:1",
             "keys": [{"from": col(INFO, "prod_code")}], "target": {"known": False, "note": "这组输入里没有产品的主表，只知道产品代码"},
             "evidence": [{"level": "静态", "text": f"{INFO} 的 prod_code：全链路直取自 {'、'.join(_origin(assets, INFO, 'prod_code'))}"}],
             "checks": [], "verified": "static", "notes": []},
            {"id": "R06", "kind": "关联", "name": "客户经理负责机会点", "from": "机会点", "to": "客户经理", "cardinality": "N:1",
             "keys": [{"from": col(INFO, "manager_id")}],
             "target": {"known": False, "note": "这组输入里没有客户经理的主表，只知道编号"},
             "evidence": [{"level": "静态", "text": f"{INFO} 的 manager_id：全链路直取自 {'、'.join(_origin(assets, INFO, 'manager_id'))}"}],
             "checks": [], "verified": "static", "notes": []},
        ],
        "actions": [
            {"id": "A01", "name": "审批通过并转成机会点", "acts_on": "机会点", "effect": "创建对象，并产生关系 R03（来源于审批单）",
             "recorded_in": [{"asset": APPL, "columns": ["approve_status_name", "approve_date", "opp_id"]},
                             {"asset": INFO, "columns": ["apply_no"]}],
             "basis": "有记录", "checks": ["O004", "O006"],
             "notes": [f"一张审批单可以拆成多个机会点（{n_split} 张各拆成 2 个）；审批表只回写第一个"]},
            {"id": "A02", "name": "直接创建", "acts_on": "机会点", "effect": "创建对象；没有来源审批单",
             "recorded_in": [{"asset": INFO, "columns": ["apply_no"]}], "basis": "有记录", "checks": ["O005"],
             "notes": [f"没有专门的记录列；来源审批单号为空的就是直接创建的，共 {n_direct} 个"]},
            {"id": "A03", "name": "阶段推进", "acts_on": "机会点", "effect": "改变属性「阶段」",
             "recorded_in": [{"asset": INFO, "columns": ["stage_code", "stage_name"]}], "basis": "只记了当前值", "checks": [],
             "notes": ["没有流水：什么时候推进的查不到"]},
            {"id": "A04", "name": "赢单 / 输单", "acts_on": "机会点", "effect": "改变属性「结果」",
             "recorded_in": [{"asset": INFO, "columns": ["status_name"]}], "basis": "只记了当前值", "checks": [], "notes": []},
            {"id": "A05", "name": "转派客户", "acts_on": "机会点", "effect": "改变关系 R04（属于客户）",
             "recorded_in": [{"asset": INFO, "columns": ["cust_id"]}], "basis": "数据推断", "checks": ["O007"],
             "notes": [f"没有专门的记录；从方案表的客户号副本与机会点当前客户号对不上推断出来：{n_transferred} 个机会点换过客户，"
                       f"它们的 {n_stale} 个方案还挂在旧客户名下"]},
            {"id": "A06", "name": "方案的创建、提交、确认", "acts_on": "方案", "effect": "改变方案的「方案状态」",
             "recorded_in": [{"asset": PLAN, "columns": ["plan_status_name"]}], "basis": "只记了当前值", "checks": [], "notes": []},
            {"id": "A07", "name": "更新预测", "acts_on": "预测", "effect": "产生新一版的预测",
             "recorded_in": [{"asset": FCST, "columns": ["fcst_version", "fcst_date"]}], "basis": "只记了当前值", "checks": [], "notes": []},
        ],
        "sources": [
            {"asset": INFO, "role": "主表", "feeds": ["对象的定义、状态、分类", "属性", "关系 R03–R06", "动作 A02–A05"],
             "anchor": ["opp_id"], "anchor_unique": True, "time_basis": "按日快照，每日重写当天分区", "manual_status": st[INFO]},
            {"asset": PLAN, "role": "明细", "feeds": ["组成部分「方案」", "关系 R01", "关系 R04 的不可靠副本", "动作 A06"],
             "anchor": ["opp_id"], "anchor_unique": False, "time_basis": "按日快照，每日重写当天分区", "manual_status": st[PLAN]},
            {"asset": FCST, "role": "度量", "feeds": ["组成部分「预测」", "关系 R02", "动作 A07"],
             "anchor": ["opp_id"], "anchor_unique": False, "time_basis": "按日快照，每日重写当天分区", "manual_status": st[FCST]},
            {"asset": APPL, "role": "过程记录", "feeds": ["动作 A01 的记录", "关系 R03 的对面"],
             "anchor": ["apply_no"], "anchor_unique": True, "time_basis": "按日快照，每日重写当天分区", "manual_status": st[APPL]},
            {"asset": CUST, "role": "邻居对象（客户）的主表", "feeds": ["关系 R04 的对面"],
             "anchor": ["cust_id"], "anchor_unique": True, "time_basis": "当前态（MERGE，不留历史）", "manual_status": st[CUST]},
        ],
        "checks": checks,
        "issues": [
            {"kind": "挂不上", "text": "预测表有 3 行挂不到机会点（已删除机会点的预测没清掉）", "affects": ["R02"],
             "evidence": ["O003：orphan_cnt=3"]},
            {"kind": "副本过期", "text": f"方案表的客户号是建方案时的副本，{n_stale} 行与机会点当前客户号不一致（{n_transferred} 个机会点转派过客户）",
             "affects": ["R04", "A05"], "evidence": [f"O007：diff_cnt={n_stale}"]},
            {"kind": "回写不完整", "text": f"审批单回写的机会点编号只记第一个，{n_split} 张审批单各拆成了 2 个机会点",
             "affects": ["R03", "A01"], "evidence": [f"O006：multi_cnt={n_split}"]},
        ],
        "notes": [
            "这一层只存关系（关联、包含、来源）和动作，不存取数路径；路径在提问时从关系里现算。",
            "关系的证据分三等：加工里就这么连（引擎从 SQL 追到的关联）> 两列追到同一个物理列 > 只是同名、靠数据验证。",
            "一条关系可以有不止一组键：可靠的标了「可靠」，不可靠的写明原因（副本过期、回写不完整）。",
            "动作大多只有当前值、没有流水；「转派客户」是从数据对不上推断出来的。",
            "产品、客户经理这组输入里没有主表，只记了代码。",
            "预测表和审批表之间没有可连的字段：要从一个到另一个，得经过机会点信息表。",
        ],
    }
    return m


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
    print("  关系:", [(r["id"], r["kind"], r["verified"]) for r in model["relations"]], "动作:", len(model["actions"]))


if __name__ == "__main__":
    main()
