"""对象级语义模型样例（机会点）的不变量——样例是以后做对象级技能的参照，不能悄悄烂掉。

样例怎么来的见 tests/fixtures/object_level/_build_sample.py（夹具模块都带 opp 前缀，不和 ontology 夹具重名）：五张合成资产各过一遍真实引擎、各出一份资产说明书，
再拼成对象说明书（连接的证据取自引擎的真实产出，跨表检查和典型路径的 SQL 在 sqlite 假库上真跑）。

这里锁住：
    资产这一层    五张表的说明书都是已验证（0 缺口 0 提醒）
    对象这一层    引用都能落地：连接指向的列、侧面指向的族、路径引用的连接、连接引用的检查，都真实存在
                 挂接事实说得通：主表的对象键唯一，补充表的不唯一；表说明书的"关于谁"与对象一致
                 数据检查的结论是设计出来的那几个（含两处故意埋的不成立）
                 典型路径真跑有结果，且"别的走法"确实更差（少、错、不全）
    视图          object_manual.html 由 object_manual.json 渲染，不残留占位符
    与仓库一致    docs/samples/object_level/object_manual.json 与现场重建的结果相同

运行:
    pytest tests/test_object_level_sample.py -v
"""

import json
import re
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FIX = PROJECT_ROOT / "tests" / "fixtures" / "object_level"
SAMPLE = PROJECT_ROOT / "docs" / "samples" / "object_level"
sys.path.insert(0, str(PROJECT_ROOT / "dws-pipeline-analyzer" / "references"))
sys.path.insert(0, str(PROJECT_ROOT / "dws-asset-ontology" / "references"))
sys.path.insert(0, str(FIX))

import _build_sample as gen  # noqa: E402
from _opp_build import ASSETS  # noqa: E402
from _opp_sim import make_db  # noqa: E402


@pytest.fixture(scope="module")
def built():
    con = make_db()
    assets = gen.build_assets(con)
    checks = gen.object_checks(con)
    manual = gen.object_manual(assets, checks, con)
    return con, assets, checks, manual


def _columns(assets, name):
    return {f["name"] for f in assets[name][0]["fields"]}


def _families(assets, name):
    return {g["id"] for g in assets[name][1]["catalog"]["groups"]}


class TestAssetLayer:
    def test_five_assets_each_a_verified_manual(self, built):
        _, assets, _, _ = built
        assert sorted(assets) == sorted(a["name"] for a in ASSETS)
        for name, (d, m, r) in assets.items():
            assert r["status"] == "verified" and not r["gaps"] and not r["reminders"], name
            assert len(m["catalog"]["groups"]) >= 4 and m["asset"] == name

    def test_engine_facts_the_object_layer_relies_on(self, built):
        """对象级的证据来自这里：主表与客户、方案与机会点在加工 SQL 里就关联；方案的机会点名称与主表同源，客户号不同源。"""
        _, assets, _, _ = built
        info, plan = assets[gen.INFO][0], assets[gen.PLAN][0]
        assert info["relations"][0]["left"]["column"] == "cust_id" and info["relations"][0]["right"]["table"] == "ods.ods_cust_info"
        assert plan["relations"][0]["left"]["table"] == "ods.ods_opp_plan" and plan["relations"][0]["right"]["table"] == "ods.ods_opp_info"
        assert assets[gen.FCST][0]["relations"] == [] and assets[gen.APPL][0]["relations"] == []
        origin = lambda d, col: {f"{p['table']}.{p['field']}" for f in d["fields"] if f["name"] == col for p in f["physical_sources"]}  # noqa: E731
        assert origin(info, "opp_name") == origin(plan, "opp_name") == {"ods.ods_opp_info.opp_name"}
        assert origin(info, "cust_id") == {"ods.ods_opp_info.cust_id"} and origin(plan, "cust_id") == {"ods.ods_opp_plan.cust_id"}
        assert origin(info, "opp_id") != origin(assets[gen.FCST][0], "opp_id")


class TestObjectLayer:
    def test_assets_attach_the_way_the_object_expects(self, built):
        _, assets, _, m = built
        by = {a["asset"]: a for a in m["assets"]}
        main = by[gen.INFO]
        assert m["object"]["main_asset"] == gen.INFO and main["role"] == "主表" and main["anchor"] == ["opp_id"] and main["anchor_unique"]
        assert by[gen.PLAN]["anchor_unique"] is False and by[gen.FCST]["anchor_unique"] is False
        assert by[gen.APPL]["role"] == "过程" and by[gen.APPL]["stage"] == "前置"
        assert by[gen.CUST]["object"] == "客户" and by[gen.CUST]["role"] == "邻居对象的主表"
        for a in m["assets"]:
            assert set(a["anchor"]) <= _columns(assets, a["asset"]), a["asset"]
        for name in (gen.INFO, gen.PLAN, gen.FCST, gen.APPL):        # 对象自己的四张表，说明书里"关于谁"都要带上对象
            assert m["object"]["name"] in assets[name][1]["row"]["subject"] or "机会点" in assets[name][1]["row"]["subject"]

    def test_every_reference_resolves(self, built):
        _, assets, checks, m = built
        check_ids = {c["id"] for c in checks}
        for l in m["links"]:
            assert l["from"]["column"] in _columns(assets, l["from"]["asset"]), l["id"]
            assert l["to"]["column"] in _columns(assets, l["to"]["asset"]), l["id"]
            assert set(l["checks"]) <= check_ids and l["evidence"] and l["cardinality"], l["id"]
            assert l["confirmed"] in ("data", "data_warn", "refuted", "static")
        for x in m["aspects"]:
            assert set(x["owner"]["families"]) <= _families(assets, x["owner"]["asset"]), x["name"]
            for c in x["copies"]:
                assert set(c["families"]) <= _families(assets, c["asset"]), (x["name"], c["asset"])
            if x.get("attach_via"):
                assert x["attach_via"] in {l["id"] for l in m["links"]}
        link_ids = {l["id"] for l in m["links"]}
        for p in m["paths"]:
            assert p["entry"]["asset"] in assets and p["hops"][0]["asset"] == p["entry"]["asset"]
            for h in p["hops"][1:]:
                assert h["mode"] and (not h.get("link") or h["link"] in link_ids), p["question"]   # 没有连接的一跳是"收拢"
            assert not re.search(r"<[^>]+>", p["sql_template"])                  # 参数都已代入
        for c in m["conflicts"]:
            assert c["evidence"] and c["advice"]

    def test_checks_show_what_was_planted(self, built):
        _, _, checks, _ = built
        holds = {c["id"]: c["holds"] for c in checks}
        assert holds == {"O001": True, "O002": True, "O003": False, "O004": True, "O005": True, "O006": True,
                         "O007": False, "O008": None}
        values = {c["id"]: c["values"] for c in checks}
        assert values["O003"]["orphan_cnt"] == 3 and values["O007"]["diff_cnt"] == 16      # 故意埋的两处
        assert values["O006"]["multi_cnt"] == 3 and values["O005"]["blank_cnt"] == 62
        confirmed = {l["id"]: l["confirmed"] for l in _built_links(built)}
        assert confirmed == {"L01": "data", "L02": "data_warn", "L03": "data_warn", "L04": "data",
                             "L05": "data", "L06": "refuted"}

    def test_paths_are_better_than_their_alternatives(self, built):
        _, _, _, m = built
        p1, p2, p3, p4 = m["paths"]
        assert p1["sample"]["rows"] == 12 and p1["alternatives"][0]["sample"]["rows"] == 6        # 近路漏了一半
        assert "被放大成" in p2["alternatives"][0]["sample"]["note"]
        assert "变成了 18 行" in p3["alternatives"][0]["sample"]["note"]
        assert p4["sample"]["rows"] == 2 and "只找到 1 个，走 L04 找到 2 个" in p4["alternatives"][0]["sample"]["note"]
        for p in m["paths"]:
            assert p["sample"]["rows"] > 0 and p["why"] and p["grain_note"]


def _built_links(built):
    return built[3]["links"]


class TestViewAndRepo:
    def test_html_is_rendered_from_the_json(self, built, tmp_path):
        _, assets, checks, manual = built
        gen.OUT = tmp_path
        gen.write_asset_files(assets)
        drill = {}
        for name, (d, m, _r) in assets.items():
            drill[name] = {"status": "verified", "families": [{"id": g["id"], "name": g["name"], "columns": []} for g in m["catalog"]["groups"]]}
        tpl = (FIX / "object_manual_view.html").read_text(encoding="utf-8")
        assert tpl.count("__PAYLOAD__") == 1 and "const DATA = JSON.parse" in tpl
        payload = json.dumps({"object": manual, "assets": drill}, ensure_ascii=False).replace("</", "<\\/")
        html = tpl.replace("__PAYLOAD__", payload)
        assert "__PAYLOAD__" not in html and json.loads(re.search(r'<script type="application/json" id="payload">(.*?)</script>', html, re.S).group(1))["object"] == manual

    def test_committed_sample_matches_a_fresh_build(self, built):
        """仓库里的样例就是现在这套代码和夹具生成的；改了任何一边都要重新生成。"""
        _, _, _, manual = built
        committed = json.loads((SAMPLE / "object_manual.json").read_text(encoding="utf-8"))
        assert committed == manual
