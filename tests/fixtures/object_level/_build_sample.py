#!/usr/bin/env python3
"""生成"机会点"对象语义模型的样例——走两个技能的真实流程（我充当模型写内容）。

    python3 tests/fixtures/object_level/_build_sample.py

  1. 资产级：五张合成资产各过一遍真实引擎（落知识草稿），资产本体技能出资产说明书（_reference_manuals：我充当
     模型写的），粒度键检查在 sqlite 假库上真跑 → 状态已验证；写成资产目录的形状（<目录>/<资产>/asset_manual.*）
  2. 对象级 prepare：跨表事实 + 空骨架 + 关联列画像脚本（对象本体技能自己的代码）
  3. 我写模型（_reference_model，先出静态版）
  4. 数据验证：关联列画像 + 模型自己的检查（MODEL_CHECKS）在 sqlite 假库上真跑，主张由工具算真假；
     我按数据改模型（数据验证版）→ check → render（md / json / html）
  5. 落到 docs/samples/object_level/（它本身就是一个对象目录）：object_model.md|json|html 在根，
     各表的资产目录 <资产>/asset_manual.md|json|html 是它的直接子文件夹；黄金文件落到 tests/fixtures/object_level/expected/

样例是以后做对象级技能的参照，也是测试的底子：样例必须等于"现在这套代码 + 夹具现场跑出来的结果"。
"""

import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
sys.path.insert(0, str(ROOT / "dws-pipeline-analyzer" / "references"))
sys.path.insert(0, str(ROOT / "dws-asset-ontology" / "references"))
sys.path.insert(0, str(ROOT / "dws-object-ontology" / "references"))
sys.path.insert(0, str(HERE))

from pipeline_core import run_from_dir  # noqa: E402

import object_checks as oc  # noqa: E402
import object_model as om  # noqa: E402
import object_view as ov  # noqa: E402
import ontology_checks as ovc  # noqa: E402
import ontology_manual as oam  # noqa: E402
import ontology_view as oav  # noqa: E402
from _opp_build import ASSETS  # noqa: E402
from _opp_sim import DATE, make_db, run_sql, to_json  # noqa: E402
from _reference_manuals import asset_manual  # noqa: E402
from _reference_model import MODEL_CHECKS, THRESHOLD_CLAIM, reference_blocks, reference_model  # noqa: E402

OUT = ROOT / "docs" / "samples" / "object_level"
EXPECTED = HERE / "expected"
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
        d = oav.build_dossier(k, asset_name=name)
        d["data_evidence"] = ovc.judge(d, [])
        t = run_sql(con, f"SELECT (SELECT COUNT(*) FROM (SELECT DISTINCT {', '.join(GRAIN[name])} FROM dws.{a['table']})) "
                         f"AS key_cnt, (SELECT COUNT(*) FROM dws.{a['table']}) AS row_cnt")
        sql = f"SELECT COUNT(DISTINCT {', '.join(GRAIN[name])}) AS key_cnt, COUNT(*) AS row_cnt FROM dws.{a['table']}"
        e = ovc.make_check(d, "粒度键唯一吗（每行对应唯一的一个" + ("客户" if name == CUST else "业务对象") + "）",
                           sql, [t], fields=GRAIN[name], kind="唯一性", claim="key_cnt = row_cnt")
        ovc.judge(d, [e])
        assert d["data_evidence"]["checks"][0]["holds"] is True, name
        m = asset_manual(name, d)
        # 画像走真实流程：逐条执行、按语句编号记、记完再按事实出下一批（和资产级技能的 log-profile 一样）
        entries, seen = [e], set()
        for _ in range(5):
            d["profile_script"] = ovc.build_profile_script(d, manual=m)
            fresh = [s for s in d["profile_script"]["statements"] if s["id"] not in seen]
            if not fresh:
                break
            for s in fresh:
                seen.add(s["id"])
                entries.append(ovc.make_statement_result(s["id"], ovc.parse_result_text(to_json(run_sql(con, s["sql"]))), s["fingerprint"]))
            ovc.judge(d, entries)
        r = oam.check_manual(m, d)
        assert r["status"] == "verified" and not r["gaps"] and not r["reminders"], (name, r)
        out[name] = (d, m, r)
        shutil.rmtree(tmp, ignore_errors=True)
    return out


def write_manuals(assets, root):
    """把五张表的资产说明书写成资产目录的形状（root/<资产>/asset_manual.md|json|html），对象级技能就从这里读。"""
    for name, (d, m, r) in assets.items():
        base = Path(root) / name
        base.mkdir(parents=True, exist_ok=True)
        full = oam.materialize(m, d)
        (base / "asset_manual.md").write_text(oam.render_manual(m, d), encoding="utf-8")
        (base / "asset_manual.json").write_text(json.dumps(full, ensure_ascii=False, indent=2), encoding="utf-8")
        (base / "asset_manual.html").write_text(oam.render_html(full), encoding="utf-8")
        (base / "summary.md").write_text(oav.render_dossier(d), encoding="utf-8")


# ── 对象这一层：走对象本体技能 ──

SAMPLE_TIME = datetime(2026, 12, 28, 10, 0, 0)


class _Frozen(datetime):
    @classmethod
    def now(cls, tz=None):
        return SAMPLE_TIME


@contextmanager
def frozen_time():
    """把技能里取"现在"的地方冻住：样例与黄金文件每次生成都一模一样，仓库里不会因为时间戳而变。"""
    mods = [oc, om, oam, ovc]
    saved = [m.datetime for m in mods]
    for m in mods:
        m.datetime = _Frozen
    try:
        yield
    finally:
        for m, d in zip(mods, saved):
            m.datetime = d


def build_object(root, con, assets=None) -> dict:
    """在一个临时目录里把对象级流程走完。root 就是对象目录：object_model.* 在根，各表的资产目录是它的直接子文件夹。"""
    assets = assets or build_assets(con)
    with frozen_time():
        return _build_object(root, con, assets)


def _build_object(root, con, assets) -> dict:
    root = Path(root)
    write_manuals(assets, root)                                   # 资产级在下一层：资产目录是网目录的直接子文件夹
    facts = ov.build_facts(ov.load_assets(root, discover=True))   # 只给网目录，自动认出下面的资产目录
    work = ov.work_dir_of(root)
    work.mkdir(parents=True, exist_ok=True)
    # prepare：跨表事实 + 骨架
    (work / "facts.md").write_text(ov.render_facts(facts), encoding="utf-8")
    om.save_model(om.model_skeleton(facts), work / "model_skeleton.json")
    # 我（模型）一块一块 put：先凭说明书里的事实写一版（静态版）
    static = reference_model(facts)
    model = om.empty_model()
    for block in reference_blocks(static):
        model, _placed = om.put_block(model, block)
    assert model == static
    static_result = om.check_model(static, facts, None)
    # check：按我写的指向起草语句（一个对象一条、每组指向一行）
    net = om.build_network(static, facts, None)
    script = oc.build_profile_script(net, facts, None)
    (work / "profile.sql").write_text(oc.render_script_sql(script), encoding="utf-8")
    oc.write_script_files(script, work / "profile")
    (work / "profile" / "results").mkdir(parents=True, exist_ok=True)
    # 数据验证：指向检查逐条执行（dbkit 的活由 sqlite 假库代劳；<数据日期> 换成实际日期），结果按编号记
    log = work / "data_log.jsonl"
    entries = []
    for s in script["statements"]:
        tables = oc.parse_result_text(to_json(run_sql(con, s["sql"].replace("<数据日期>", DATE))))
        entries.append(oc.make_statement_result(s["id"], tables, s["fingerprint"]))
    # 我看了结果：机会点的 3 条指向里有 1 条没全部匹配（预测表 3 行孤儿）——它仍是可用的键，按阈值把这一条重记
    s1 = script["statements"][0]
    assert s1["key"] == "机会点"
    again = oc.make_statement_result(s1["id"], oc.parse_result_text(to_json(run_sql(con, s1["sql"].replace("<数据日期>", DATE)))), s1["fingerprint"])
    again["claim"] = THRESHOLD_CLAIM
    entries.append(again)
    # 我自己的检查（SQL 我写、主张我写，真假由工具算）
    for c in MODEL_CHECKS:
        entries.append(oc.make_check(c["purpose"], c["sql"], [run_sql(con, c["sql"])], kind=c["kind"], claim=c["claim"],
                                     assets=c["assets"]))
    for e in entries:
        oc.append_log(log, e)
    evidence = oc.judge(oc.read_log(log), script=script)
    oc.save_evidence(evidence, work)
    (work / "profile_script.json").write_text(json.dumps(script, ensure_ascii=False, indent=2), encoding="utf-8")
    assert not evidence["errors"] and not evidence["stale"], evidence
    (work / "verification_report.md").write_text(oc.render_verification_report(evidence, "网"), encoding="utf-8")
    # 我按数据改模型（数据验证版），再出
    model = reference_model(facts, evidence)
    result = om.check_model(model, facts, evidence)
    assert result["status"] == "verified" and not result["gaps"] and not result["reminders"], result
    om.save_model(model, work / "model.json")
    full = om.materialize(model, facts, evidence, object_dir=str(root))
    (root / "object_model.md").write_text(om.render_model(model, facts, evidence, object_dir=str(root)), encoding="utf-8")
    (root / "object_model.json").write_text(json.dumps(full, ensure_ascii=False, indent=2), encoding="utf-8")
    (root / "object_model.html").write_text(om.render_html(full, facts), encoding="utf-8")
    return {"assets": assets, "facts": facts, "evidence": evidence, "static": static, "model": model,
            "static_result": static_result, "result": result, "full": full, "root": root, "script": script}


def _norm_time(text: str) -> str:
    return re.sub(r"生成时间[： ]\d{4}-\d\d-\d\d \d\d:\d\d(:\d\d)?", lambda m: m.group(0).split("：")[0].split(" ")[0] + "<T>" if "：" in m.group(0) else m.group(0)[:4] + " <T>", text)


def write_goldens(built: dict) -> None:
    """黄金文件：facts.md、schema.md、profile.sql、object_model.static.md、object_model.verified.md、verification_report.md。"""
    EXPECTED.mkdir(parents=True, exist_ok=True)
    facts, work = built["facts"], ov.work_dir_of(built["root"])
    (EXPECTED / "facts.md").write_text(ov.render_facts(facts), encoding="utf-8")
    (EXPECTED / "schema.md").write_text(om.model_schema_doc(), encoding="utf-8")
    (EXPECTED / "profile.sql").write_text(
        re.sub(r"生成时间：\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", "生成时间：<T>", (work / "profile.sql").read_text(encoding="utf-8")),
        encoding="utf-8")
    (EXPECTED / "object_model.static.md").write_text(
        re.sub(r"生成时间 \d{4}-\d\d-\d\d \d\d:\d\d", "生成时间 <T>",
               om.render_model(built["static"], facts, None, object_dir=str(built["root"])), ), encoding="utf-8")
    (EXPECTED / "object_model.verified.md").write_text(
        re.sub(r"生成时间 \d{4}-\d\d-\d\d \d\d:\d\d", "生成时间 <T>",
               om.render_model(built["model"], facts, built["evidence"], object_dir=str(built["root"]))), encoding="utf-8")
    (EXPECTED / "verification_report.md").write_text((work / "verification_report.md").read_text(encoding="utf-8"), encoding="utf-8")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="obj_sample_object_"))
    try:
        built = build_object(tmp, make_db())
        OUT.mkdir(parents=True, exist_ok=True)
        for name in ("object_model.md", "object_model.json", "object_model.html"):
            shutil.copy2(tmp / name, OUT / name)
        if (OUT / "assets").exists():                 # 旧布局（资产目录隔了一层 assets/）
            shutil.rmtree(OUT / "assets")
        with frozen_time():
            write_manuals(built["assets"], OUT)
        if "--no-golden" not in sys.argv:
            write_goldens(built)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    checks = built["evidence"]["checks"]
    print(f"样例已生成: {OUT}")
    print("  静态版:", built["static_result"]["status"], f"（缺口 {len(built['static_result']['gaps'])}｜提醒 {len(built['static_result']['reminders'])}）")
    print("  数据版:", built["result"]["status"], f"（缺口 {len(built['result']['gaps'])}｜提醒 {len(built['result']['reminders'])}）")
    print("  检查:", [(c["id"], c["holds"]) for c in checks])


if __name__ == "__main__":
    main()
