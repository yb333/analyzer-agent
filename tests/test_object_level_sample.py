"""对象级语义模型样例（机会点）的不变量——样例是以后做对象级技能的参照，不能悄悄烂掉。

样例怎么来的见 tests/fixtures/object_level/_build_sample.py（夹具模块都带 opp 前缀，不和 ontology 夹具重名）：
五张合成资产各过一遍真实引擎、各出一份资产说明书，再按本体的方式拼成对象语义模型
（定义 / 属性 / 组成部分 / 关系 / 动作 / 数据来源；连接的证据取自引擎的真实产出，跨表检查在 sqlite 假库上真跑）。

这里锁住：
    资产这一层    五张表的说明书都是已验证（0 缺口 0 提醒）；对象级依赖的引擎事实都在
    只存关系      模型里没有取数路径；关系、动作上的引用（键的列、检查、动作、组成部分）都能落地
    挂接事实      主表里对象键唯一、方案和预测里不唯一；审批表回写的键标成不可靠
    数据检查      结论是设计出来的那几个（含两处故意埋的不成立）
    视图          object_model.html 由 object_model.json 渲染，不残留占位符
    与仓库一致    docs/samples/object_level/object_model.json 与现场重建的结果相同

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

INFO, PLAN, FCST, APPL, CUST = gen.INFO, gen.PLAN, gen.FCST, gen.APPL, gen.CUST


@pytest.fixture(scope="module")
def built():
    con = make_db()
    assets = gen.build_assets(con)
    checks = gen.object_checks(con)
    model = gen.object_model(assets, checks, con)
    return con, assets, checks, model


def _columns(assets, name):
    return {f["name"] for f in assets[name][0]["fields"]}


def _families(assets, name):
    return {g["id"] for g in assets[name][1]["catalog"]["groups"]}


def _origin(d, col):
    return {f"{p['table']}.{p['field']}" for f in d["fields"] if f["name"] == col for p in f["physical_sources"]}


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
        info, plan = assets[INFO][0], assets[PLAN][0]
        assert info["relations"][0]["left"]["column"] == "cust_id" and info["relations"][0]["right"]["table"] == "ods.ods_cust_info"
        assert plan["relations"][0]["left"]["table"] == "ods.ods_opp_plan" and plan["relations"][0]["right"]["table"] == "ods.ods_opp_info"
        assert assets[FCST][0]["relations"] == [] and assets[APPL][0]["relations"] == []
        assert _origin(info, "opp_name") == _origin(plan, "opp_name") == {"ods.ods_opp_info.opp_name"}
        assert _origin(info, "cust_id") == {"ods.ods_opp_info.cust_id"} and _origin(plan, "cust_id") == {"ods.ods_opp_plan.cust_id"}
        assert _origin(info, "opp_id") != _origin(assets[FCST][0], "opp_id")


class TestObjectModel:
    def test_it_stores_relations_and_actions_but_no_paths(self, built):
        m = built[3]
        assert set(m) == {"schema_version", "object", "properties", "parts", "relations", "actions", "sources",
                          "checks", "issues", "notes"}
        assert [r["kind"] for r in m["relations"]] == ["包含", "包含", "来源", "关联", "关联", "关联"]
        assert [a["name"] for a in m["actions"]][:2] == ["审批通过并转成机会点", "直接创建"]
        assert not any("path" in k or "sql_template" in k for k in m) and "路径" in m["notes"][0]

    def test_identity_and_attachment(self, built):
        _, assets, _, m = built
        o = m["object"]
        assert o["name"] == "机会点" and o["key"] == {"name": "机会点编号", "column": "opp_id"} and o["count"] == 120
        uniq = {x["asset"]: x["unique"] for x in o["identity_in"]}
        assert uniq == {INFO: True, PLAN: False, FCST: False, APPL: True}
        for x in o["identity_in"]:
            assert set(x["columns"]) <= _columns(assets, x["asset"]) and x["how"]
        main = next(s for s in m["sources"] if s["role"] == "主表")
        assert main["asset"] == INFO and main["anchor"] == ["opp_id"] and main["anchor_unique"]
        assert [s["role"] for s in m["sources"]] == ["主表", "明细", "度量", "过程记录", "邻居对象（客户）的主表"]
        assert [s["asset"] for s in m["sources"]] == [INFO, PLAN, FCST, APPL, CUST]
        for name in (INFO, PLAN, FCST, APPL):                 # 对象自己的四张表，说明书里"关于谁"都要带上机会点
            assert "机会点" in assets[name][1]["row"]["subject"]
        assert [s["name"] for s in o["state"]] == ["阶段", "结果"]
        assert o["classifications"][0]["values"] == [{"value": "审批转来", "count": 58}, {"value": "直接创建", "count": 62}]

    def test_every_reference_resolves(self, built):
        _, assets, checks, m = built
        check_ids = {c["id"] for c in checks}
        rel_ids = {r["id"] for r in m["relations"]}
        act_ids = {a["id"] for a in m["actions"]}
        known = set(assets)

        def source_ok(s, where):
            assert s["asset"] in known and s["column"] in _columns(assets, s["asset"]), where
            assert s["family"] in _families(assets, s["asset"]), where

        for g in m["properties"]:
            for it in g["items"]:
                source_ok(it["source"], it["name"])
                for c in it["copies"]:
                    assert c["asset"] in known and c["family"] in _families(assets, c["asset"]), it["name"]
        for p in m["parts"]:
            assert p["attach_via"] in rel_ids and p["source"] in known
            assert set(p["key"] + p["attach_key"]) <= _columns(assets, p["source"])
            for it in p["properties"]:
                source_ok(it["source"], f"{p['name']}.{it['name']}")
            for c in p["carried_copies"]:
                assert set(c["columns"]) <= _columns(assets, c["asset"])
        for r in m["relations"]:
            assert r["kind"] in ("关联", "包含", "来源") and r["evidence"] and r["cardinality"], r["id"]
            assert set(r["checks"]) <= check_ids, r["id"]
            for ref in (r.get("produced_by"), r.get("changed_by")):
                assert not ref or ref in act_ids, r["id"]
            for k in r["keys"]:
                assert k["from"]["asset"] in known and k["from"]["column"] in _columns(assets, k["from"]["asset"]), r["id"]
                if k.get("to"):
                    assert k["to"]["asset"] in known and k["to"]["column"] in _columns(assets, k["to"]["asset"]), r["id"]
                assert k.get("reliable", True) in (True, False) and (k.get("reliable", True) or k.get("note")), r["id"]
            if r.get("target") and not r["target"]["known"]:
                assert len(r["keys"]) == 1 and r["target"]["note"], r["id"]
        for a in m["actions"]:
            assert a["effect"] and a["basis"] in ("有记录", "只记了当前值", "数据推断"), a["id"]
            assert set(a["checks"]) <= check_ids
            for rec in a["recorded_in"]:
                assert rec["asset"] in known and set(rec["columns"]) <= _columns(assets, rec["asset"]), a["id"]
        for i in m["issues"]:
            assert i["evidence"] and set(i["affects"]) <= (rel_ids | act_ids)
        for s in m["sources"]:
            assert s["asset"] in known and set(s["anchor"]) <= _columns(assets, s["asset"]) and s["feeds"]

    def test_checks_show_what_was_planted(self, built):
        _, _, checks, m = built
        holds = {c["id"]: c["holds"] for c in checks}
        assert holds == {"O001": True, "O002": True, "O003": False, "O004": True, "O005": True, "O006": True,
                         "O007": False, "O008": None}
        values = {c["id"]: c["values"] for c in checks}
        assert values["O003"]["orphan_cnt"] == 3 and values["O007"]["diff_cnt"] == 16      # 故意埋的两处
        assert values["O006"]["multi_cnt"] == 3 and values["O005"]["blank_cnt"] == 62
        verified = {r["id"]: r["verified"] for r in m["relations"]}
        assert verified == {"R01": "data", "R02": "data_warn", "R03": "data", "R04": "data", "R05": "static", "R06": "static"}
        r04 = next(r for r in m["relations"] if r["id"] == "R04")
        assert r04["keys"][0]["reliable"] is True and r04["keys"][1]["reliable"] is False      # 方案表的客户号副本
        r03 = next(r for r in m["relations"] if r["id"] == "R03")
        assert r03["keys"][1]["reliable"] is False and "只记第一个" in r03["keys"][1]["note"]   # 审批表回写
        inferred = [a["id"] for a in m["actions"] if a["basis"] == "数据推断"]
        assert inferred == ["A05"] and {i["kind"] for i in m["issues"]} == {"挂不上", "副本过期", "回写不完整"}


class TestViewAndRepo:
    def test_html_is_rendered_from_the_json(self, built):
        _, _, _, model = built
        html = (SAMPLE / "object_model.html").read_text(encoding="utf-8")
        tpl = (FIX / "object_model_view.html").read_text(encoding="utf-8")
        assert tpl.count("__PAYLOAD__") == 1 and "const DATA = JSON.parse" in tpl
        assert "__PAYLOAD__" not in html
        payload = json.loads(re.search(r'<script type="application/json" id="payload">(.*?)</script>', html, re.S).group(1))
        assert payload["model"] == model and set(payload["assets"]) == {a["name"] for a in ASSETS}
        for tab in ("概览", "定义", "属性", "关系", "动作", "数据来源"):            # 标签页由脚本渲染，查模板里的清单
            assert f", '{tab}'" in tpl, tab

    def test_committed_sample_matches_a_fresh_build(self, built):
        """仓库里的样例就是现在这套代码和夹具生成的；改了任何一边都要重新生成。"""
        committed = json.loads((SAMPLE / "object_model.json").read_text(encoding="utf-8"))
        assert committed == built[3]
