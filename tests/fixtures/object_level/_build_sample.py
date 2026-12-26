#!/usr/bin/env python3
"""生成"机会点"对象说明书的样例（对象级语义模型，纸面样例，不是技能）。

    python3 tests/fixtures/object_level/_build_sample.py

做的事：
  1. 五张合成资产各过一遍真实引擎（落知识草稿），各写一份资产说明书（_reference_manuals：我充当模型），
     粒度键检查在 sqlite 假库上真跑 → 状态已验证
  2. 对象说明书（_object_manual：我充当模型）：表的角色与挂接 / 有什么 / 连接（证据取自引擎的真实产出）/
     典型问题的取数路径 / 跨表的数据检查（真跑）/ 矛盾
  3. 典型路径里的 SQL 模板在假库上真跑一遍，记下样例参数与行数
  4. 落到 docs/samples/object_level/：object_manual.json、object_manual.html（视图）、assets/*/asset_manual.md|json

设计上它是对象级的输入样例 + 参考说明书；以后做对象级技能时，这套夹具和参考说明书就是测试的底子。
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


# ── 对象说明书（我充当模型写的参考）──

def _fid(assets, asset, col):
    return next(f["id"] for f in assets[asset][0]["fields"] if f["name"] == col)


def _fam(assets, asset, name):
    return next(g["id"] for g in assets[asset][1]["catalog"]["groups"] if g["name"] == name)


def _origin(assets, asset, col):
    return sorted({f"{p['table']}.{p['field']}" for f in assets[asset][0]["fields"] if f["name"] == col
                   for p in f["physical_sources"]})


def _rel(assets, asset):
    return [ov.relation_text(r) for r in assets[asset][0]["relations"]]


def _path(con, question, purpose_sql, params):
    sql = purpose_sql
    for k, v in params.items():
        sql = sql.replace(f"<{k}>", v)
    t = run_sql(con, sql)
    return sql, len(t["rows"])


def object_manual(assets, checks, con):
    ck = {c["id"]: c for c in checks}
    conf = "static"
    D = f"<数据日期>"
    customer = {"object": "客户", "asset": CUST, "column": "cust_id"}

    def link(lid, name, frm, to, kind, card, evidence, check_ids, confirmed="data", note=""):
        # confirmed: data = 数据验证通过；data_warn = 验证过但有要注意的；refuted = 验证下来不可靠；static = 没用数据验证
        return {"id": lid, "name": name, "from": frm, "to": to, "kind": kind, "cardinality": card,
                "evidence": evidence, "checks": check_ids, "confirmed": confirmed, "note": note}

    links = [
        link("L01", "方案挂在机会点上", {"asset": PLAN, "column": "opp_id"}, {"asset": INFO, "column": "opp_id"}, "挂接", "N:1",
             [{"level": "加工里就这么连", "text": f"{PLAN} 的加工 SQL 里就关联了：{_rel(assets, PLAN)[0]}"},
              {"level": "数据", "text": f"{ck['O002']['id']}：挂不到机会点的方案 {ck['O002']['result']}（成立）"}],
             ["O002"]),
        link("L02", "预测挂在机会点上", {"asset": FCST, "column": "opp_id"}, {"asset": INFO, "column": "opp_id"}, "挂接",
             "N:1（一个机会点 6 行，每月一行）",
             [{"level": "同名", "text": f"两列都叫 opp_id，但物理来源不同（预测表来自 {'、'.join(_origin(assets, FCST, 'opp_id'))}，"
                                       f"机会点信息来自 {'、'.join(_origin(assets, INFO, 'opp_id'))}）——加工里没有关联，只凭名字不能认定"},
              {"level": "数据", "text": f"{ck['O003']['id']}：挂不到机会点的预测 {ck['O003']['result']}（不成立，见矛盾 1）"}],
             ["O003", "O008"], confirmed="data_warn", note="预测表里有 3 行挂不到机会点：取数时要过滤掉"),
        link("L03", "审批单回写的机会点", {"asset": APPL, "column": "opp_id"}, {"asset": INFO, "column": "opp_id"}, "延续",
             "1:1（只记第一个；一单拆成多个时其余的不记）",
             [{"level": "同名", "text": "两列都叫 opp_id，物理来源不同；审批通过后由审批单回写"},
              {"level": "数据", "text": f"{ck['O004']['id']}：回写的编号都找得到（{ck['O004']['result']}）；"
                                       f"{ck['O006']['id']}：有 {ck['O006']['result']} 张审批单转成了多个机会点"}],
             ["O004", "O006"], confirmed="data_warn", note="回写不完整：由审批单找机会点要走 L04 反查"),
        link("L04", "机会点来自审批单", {"asset": INFO, "column": "apply_no"}, {"asset": APPL, "column": "apply_no"}, "延续", "N:1",
             [{"level": "同名", "text": f"两列都叫 apply_no，物理来源不同（机会点信息来自 {'、'.join(_origin(assets, INFO, 'apply_no'))}，"
                                       f"审批表来自 {'、'.join(_origin(assets, APPL, 'apply_no'))}）"},
              {"level": "数据", "text": f"{ck['O005']['id']}：来源审批单号都找得到（orphan_cnt={ck['O005']['values']['orphan_cnt']}）；"
                                       f"另有 {ck['O005']['values']['blank_cnt']} 个机会点是直接创建的（来源为空）"}],
             ["O005"]),
        link("L05", "机会点属于客户", {"asset": INFO, "column": "cust_id"}, customer, "关联", "N:1",
             [{"level": "加工里就这么连", "text": f"{INFO} 的加工 SQL 里就关联了：{_rel(assets, INFO)[0]}"},
              {"level": "数据", "text": f"{ck['O001']['id']}：找不到客户的机会点 {ck['O001']['result']}（成立）"}],
             ["O001"]),
        link("L06", "（近路）方案表自带的客户号", {"asset": PLAN, "column": "cust_id"}, customer, "关联", "N:1",
             [{"level": "同名", "text": f"与机会点信息的 cust_id 同名，但物理来源不同（方案表来自 {'、'.join(_origin(assets, PLAN, 'cust_id'))}，"
                                       f"机会点信息来自 {'、'.join(_origin(assets, INFO, 'cust_id'))}）：它是建方案时记下的副本"},
              {"level": "数据", "text": f"{ck['O007']['id']}：与机会点当前客户号不一致的方案 {ck['O007']['result']}（不成立，见矛盾 2）"}],
             ["O007"], confirmed="refuted", note="不可靠：转派过客户的机会点，它的方案还挂在旧客户名下"),
    ]

    fam = lambda a, n: _fam(assets, a, n)  # noqa: E731
    aspects = [
        {"name": "基本信息", "kind": "属性", "meaning": "机会点自己的名称、产品、预计成交日期、阶段、状态、金额",
         "owner": {"asset": INFO, "families": [fam(INFO, "基本信息"), fam(INFO, "阶段与状态"), fam(INFO, "机会点金额")]},
         "copies": [{"asset": PLAN, "families": [fam(PLAN, "借来的")], "note": "方案表带了一份机会点名称（与主表同源）"}]},
        {"name": "方案", "kind": "明细", "meaning": "机会点名下的方案，一个机会点可以有多个",
         "owner": {"asset": PLAN, "families": [fam(PLAN, "方案内容"), fam(PLAN, "方案金额"), fam(PLAN, "方案状态")]},
         "attach_via": "L01", "copies": []},
        {"name": "预测", "kind": "度量", "meaning": "对机会点未来各个月份的金额与数量的预测，一个机会点 6 行",
         "owner": {"asset": FCST, "families": [fam(FCST, "预测度量"), fam(FCST, "预测版本")]},
         "attach_via": "L02", "copies": []},
        {"name": "审批（来龙去脉）", "kind": "过程", "meaning": "机会点在成为机会点之前的审批单：申请了什么、谁批的、什么时候批的",
         "owner": {"asset": APPL, "families": [fam(APPL, "申请内容"), fam(APPL, "申请金额"), fam(APPL, "审批结果")]},
         "attach_via": "L04", "copies": []},
        {"name": "关联对象", "kind": "关联", "meaning": "属于哪个客户、谁负责、来自哪张审批单",
         "owner": {"asset": INFO, "families": [fam(INFO, "关联对象"), fam(INFO, "借来的客户名称")]},
         "copies": [{"asset": PLAN, "families": [fam(PLAN, "借来的")], "note": "方案表的客户号副本——不可靠，见 L06"}]},
    ]

    # 典型路径：SQL 在假库上真跑
    cust_with_plans = run_sql(con, """SELECT o.cust_id,
        (SELECT COUNT(*) FROM dws.dwb_opp_info_d o2 JOIN dws.dwb_opp_plan_d p ON p.opp_id = o2.opp_id WHERE o2.cust_id = o.cust_id) AS main_n,
        (SELECT COUNT(*) FROM dws.dwb_opp_plan_d p WHERE p.cust_id = o.cust_id) AS short_n
        FROM dws.dwb_opp_info_d o GROUP BY o.cust_id
        HAVING main_n <> short_n AND main_n >= 4 ORDER BY main_n DESC, o.cust_id LIMIT 1""")["rows"][0][0]
    split_apply = run_sql(con, "SELECT apply_no FROM dws.dwb_opp_info_d WHERE apply_no IS NOT NULL GROUP BY apply_no "
                               "HAVING COUNT(*) > 1 ORDER BY apply_no LIMIT 1")["rows"][0][0]
    P = {"cust": cust_with_plans, "apply": split_apply}
    sql1, n1 = _path(con, "方案", f"""SELECT c.cust_name, o.opp_id, o.opp_name, p.plan_id, p.plan_name, p.plan_amt
FROM dws.dim_customer c
JOIN dws.dwb_opp_info_d o ON o.cust_id = c.cust_id AND o.data_date = '{D}'
JOIN dws.dwb_opp_plan_d p ON p.opp_id = o.opp_id AND p.data_date = '{D}'
WHERE c.cust_id = '<客户编号>'""", {"客户编号": P["cust"], "数据日期": DATE})
    sql1b, n1b = _path(con, "方案近路", f"""SELECT p.cust_id AS plan_cust, o.cust_id AS opp_cust, p.plan_id
FROM dws.dwb_opp_plan_d p
JOIN dws.dwb_opp_info_d o ON p.opp_id = o.opp_id
WHERE p.cust_id = '<客户编号>'""", {"客户编号": P["cust"]})
    sql2, n2 = _path(con, "金额", f"""SELECT c.cust_id, c.cust_name, COUNT(*) AS opp_cnt, SUM(o.opp_amt) AS opp_amt_total
FROM dws.dim_customer c
JOIN dws.dwb_opp_info_d o ON o.cust_id = c.cust_id AND o.data_date = '{D}'
WHERE c.cust_id = '<客户编号>'
GROUP BY c.cust_id, c.cust_name""", {"客户编号": P["cust"], "数据日期": DATE})
    sql3, n3 = _path(con, "预测", f"""SELECT o.opp_id, o.opp_name, o.opp_amt, f.fcst_amt_6m
FROM dws.dwb_opp_info_d o
JOIN dws.dim_customer c ON c.cust_id = o.cust_id
LEFT JOIN (SELECT opp_id, SUM(fcst_amt) AS fcst_amt_6m FROM dws.dwb_opp_fcst_m
           WHERE data_date = '{D}' GROUP BY opp_id) f ON f.opp_id = o.opp_id
WHERE c.cust_id = '<客户编号>' AND o.data_date = '{D}'""", {"客户编号": P["cust"], "数据日期": DATE})
    sql4, n4 = _path(con, "审批", f"""SELECT a.apply_no, o.opp_id, o.opp_name, o.opp_amt
FROM dws.dwb_opp_approval_d a
JOIN dws.dwb_opp_info_d o ON o.apply_no = a.apply_no AND o.data_date = '{D}'
WHERE a.apply_no = '<审批单号>' AND a.data_date = '{D}'""", {"审批单号": P["apply"], "数据日期": DATE})
    n4b = run_sql(con, f"SELECT COUNT(*) AS n FROM dws.dwb_opp_approval_d a JOIN dws.dwb_opp_info_d o ON o.opp_id = a.opp_id "
                       f"WHERE a.apply_no = '{P['apply']}'")["rows"][0][0]
    sql2b, n2b = _path(con, "金额错误走法", f"""SELECT SUM(o.opp_amt) AS opp_amt_total
FROM dws.dim_customer c
JOIN dws.dwb_opp_info_d o ON o.cust_id = c.cust_id AND o.data_date = '{D}'
JOIN dws.dwb_opp_plan_d p ON p.opp_id = o.opp_id AND p.data_date = '{D}'
WHERE c.cust_id = '<客户编号>'""", {"客户编号": P["cust"], "数据日期": DATE})
    t2 = run_sql(con, sql2)["rows"][0][3]
    t2b = run_sql(con, sql2b)["rows"][0][0]
    sql3b, n3b = _path(con, "预测错误走法", f"""SELECT o.opp_id, o.opp_name, o.opp_amt
FROM dws.dwb_opp_info_d o
JOIN dws.dim_customer c ON c.cust_id = o.cust_id
JOIN dws.dwb_opp_fcst_m f ON f.opp_id = o.opp_id AND f.data_date = '{D}'
WHERE c.cust_id = '<客户编号>' AND o.data_date = '{D}'""", {"客户编号": P["cust"], "数据日期": DATE})

    def hop(asset, grain, link=None, mode="", note=""):
        """路径上的一跳：到哪张表、粒度变成什么；走哪条连接、是展开还是先收拢。没有连接的一跳是在本层收拢。"""
        h = {"asset": asset, "grain": grain}
        if link:
            h["link"] = link
        if mode:
            h["mode"] = mode
        if note:
            h["note"] = note
        return h

    paths = [
        {"question": "某个客户提供的机会点方案", "entry": {"asset": CUST, "how": "客户编号"}, "want": "方案清单",
         "hops": [hop(CUST, "客户"), hop(INFO, "机会点", "L05", "展开", "一个客户有多个机会点"),
                  hop(PLAN, "方案", "L01", "展开", "一个机会点可能有多个方案")],
         "why": "走主线：客户 → 机会点主表 → 方案。两跳都有证据、都验证过；结果一行一个方案。",
         "alternatives": [{"hops": [CUST, "L06", PLAN], "verdict": "不采用",
                           "why": f"只要一跳，但方案表的客户号是建方案时的副本：{ck['O007']['values']['diff_cnt']} 行与机会点当前客户不一致（O007）——转派过客户的机会点，方案会留在旧客户名下",
                           "sample": {"rows": n1b, "note": f"同一个客户：走主线 {n1} 行，走近路 {n1b} 行"}}],
         "grain_note": "一行一个方案；要数机会点个数得先按机会点去重",
         "sql_template": sql1, "sample": {"params": {"客户编号": P["cust"]}, "rows": n1}},
        {"question": "某个客户的机会点金额合计", "entry": {"asset": CUST, "how": "客户编号"}, "want": "机会点个数、金额合计",
         "hops": [hop(CUST, "客户"), hop(INFO, "机会点", "L05", "展开"), hop(INFO, "客户", None, "收拢", "按客户汇总：个数、金额")],
         "why": "到主表就停。金额在主表上，不要带方案表或预测表——会按方案数、月份数重复。",
         "alternatives": [{"hops": [CUST, "L05", INFO, "L01", PLAN], "verdict": "错误",
                           "why": "带方案表后机会点金额会按方案数重复",
                           "sample": {"note": f"金额合计从 {t2:,.0f} 被放大成 {t2b:,.0f}（有 3 个方案的机会点被数了 3 次）"}}],
         "grain_note": "先各自在自己那一层收拢，再往上挂", "sql_template": sql2,
         "sample": {"params": {"客户编号": P["cust"]}, "rows": n2}},
        {"question": "某个客户的机会点，以及它们未来 6 个月的预测金额合计", "entry": {"asset": CUST, "how": "客户编号"},
         "want": "每个机会点一行：名称、金额、预测合计",
         "hops": [hop(CUST, "客户"), hop(INFO, "机会点", "L05", "展开"),
                  hop(FCST, "机会点", "L02", "先收拢", "预测表先按机会点把 6 个月加起来，再挂回机会点")],
         "why": "预测是一对多，直接连会一个机会点变 6 行；先按机会点收拢再挂回，粒度保持一行一个机会点。",
         "alternatives": [{"hops": [INFO, "L02", FCST], "verdict": "错误", "why": "直接连预测表：机会点金额会按月份数重复",
                           "sample": {"note": f"同一个客户的 {n3} 个机会点变成了 {n3b} 行，每个机会点的金额重复了 6 次"}}],
         "grain_note": "没有预测的机会点也要保留（左连接）", "sql_template": sql3,
         "sample": {"params": {"客户编号": P["cust"]}, "rows": n3}},
        {"question": "某张审批单后来产生的全部机会点", "entry": {"asset": APPL, "how": "审批单号"}, "want": "机会点清单",
         "hops": [hop(APPL, "审批单"), hop(INFO, "机会点", "L04", "展开", "反过来走：用机会点表里的来源审批单号找，拆单的也能找全")],
         "why": "L04 是 N:1 的，反过来就是一张审批单对多个机会点，走它能把拆单的找全。",
         "alternatives": [{"hops": [APPL, "L03", INFO], "verdict": "不完整",
                           "why": "回写的机会点编号只记第一个",
                           "sample": {"note": f"这张审批单走 L03 只找到 {n4b} 个，走 L04 找到 {n4} 个"}}],
         "grain_note": "只数已转成的；审批中、驳回的单子一个也没有", "sql_template": sql4,
         "sample": {"params": {"审批单号": P["apply"]}, "rows": n4}},
    ]

    conflicts = [
        {"kind": "挂不上", "text": "预测表有 3 行挂不到机会点（已删除机会点的预测没清掉）", "evidence": ["O003：orphan_cnt=3"],
         "advice": "取数时用内连接，或先过滤掉挂不上的行"},
        {"kind": "副本过期", "text": f"方案表的客户号是建方案时的副本，{ck['O007']['values']['diff_cnt']} 行与机会点当前客户号不一致（5 个机会点转派过客户）",
         "evidence": ["O007：diff_cnt>0"], "advice": "涉及客户归属的取数走机会点信息表，不用方案表的客户号"},
        {"kind": "回写不完整", "text": "审批单回写的机会点编号只记第一个，3 张审批单各拆成了 2 个机会点", "evidence": ["O006：multi_cnt=3"],
         "advice": "由审批单找机会点时，用机会点表里的来源审批单号反查"},
    ]

    a = {n: v[2]["status"] for n, v in assets.items()}
    return {
        "schema_version": "0.1",
        "object": {
            "name": "机会点", "aliases": [], "one_sentence":
                "一个可能成交的销售机会：属于某个客户、针对某个产品、有金额、有阶段；前面有审批单，后面挂着方案和预测。",
            "main_asset": INFO, "key": "opp_id",
            "lifecycle": "审批单（前置）→ 机会点（本体，每日快照）→ 方案、预测（后续的补充说明）",
            "evidence": [f"{INFO} 说明书：关于「机会点」，粒度键 (opp_id, data_date)",
                         "审批通过才转成机会点（审批表回写机会点编号）", "方案、预测都以机会点编号挂接"],
            "confirmation": conf},
        "assets": [
            {"asset": INFO, "object": "机会点", "role": "主表", "stage": "本体", "row": "一行是一个机会点在某数据日期的状态",
             "anchor": ["opp_id"], "anchor_unique": True, "rows_per_object": "1", "time_basis": "按日快照，每日重写当天分区",
             "manual_status": a[INFO]},
            {"asset": PLAN, "object": "机会点", "role": "补充", "stage": "后续", "row": "一行是一个机会点方案在某数据日期的状态",
             "anchor": ["opp_id"], "anchor_unique": False,
             "rows_per_object": f"平均 {ck['O008']['values']['plans_per_opp']} 个",
             "time_basis": "按日快照，每日重写当天分区", "manual_status": a[PLAN]},
            {"asset": FCST, "object": "机会点", "role": "补充", "stage": "后续", "row": "一行是一个机会点在一个预测月份的预测",
             "anchor": ["opp_id"], "anchor_unique": False,
             "rows_per_object": f"平均 {ck['O008']['values']['fcst_rows_per_opp']} 行",
             "time_basis": "按日快照，每日重写当天分区", "manual_status": a[FCST]},
            {"asset": APPL, "object": "机会点", "role": "过程", "stage": "前置", "row": "一行是一张审批单在某数据日期的状态",
             "anchor": ["apply_no"], "anchor_unique": True, "rows_per_object": "审批单自己的键；通过后转成机会点",
             "time_basis": "按日快照，每日重写当天分区", "manual_status": a[APPL]},
            {"asset": CUST, "object": "客户", "role": "邻居对象的主表", "stage": "—", "row": "一行是一个客户的当前状态",
             "anchor": ["cust_id"], "anchor_unique": True, "rows_per_object": "1", "time_basis": "当前态（MERGE，不留历史）",
             "manual_status": a[CUST]},
        ],
        "aspects": aspects,
        "links": links,
        "checks": checks,
        "paths": paths,
        "conflicts": conflicts,
        "notes": [
            "连接的证据分三等：加工里就这么连（引擎从 SQL 追到的关联）> 两列追到同一个物理列 > 只是同名、靠数据验证。",
            "路径里的「展开」是粒度变细（一对多），「先收拢」是先在那一层按对象键汇总再挂回去，「收拢」是最终汇总。",
            "预测表和审批表之间没有可连的字段：要从一个到另一个，得经过机会点信息表。",
        ],
    }


def main():
    con = make_db()
    assets = build_assets(con)
    OUT.mkdir(parents=True, exist_ok=True)
    write_asset_files(assets)
    checks = object_checks(con)
    manual = object_manual(assets, checks, con)
    (OUT / "object_manual.json").write_text(json.dumps(manual, ensure_ascii=False, indent=2), encoding="utf-8")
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
    tpl = (HERE / "object_manual_view.html").read_text(encoding="utf-8")
    payload = json.dumps({"object": manual, "assets": drill}, ensure_ascii=False).replace("</", "<\\/")
    (OUT / "object_manual.html").write_text(tpl.replace("__PAYLOAD__", payload), encoding="utf-8")
    print(f"样例已生成: {OUT}")
    print("  检查:", [(c["id"], c["holds"]) for c in checks])
    for p in manual["paths"]:
        print("  路径:", p["question"], "| 主线", p["sample"]["rows"], "行", [(a["verdict"], a["sample"]) for a in p["alternatives"]])


if __name__ == "__main__":
    main()
