"""对象级语义模型样例（机会点）的不变量——样例是以后做对象级技能的参照，不能悄悄烂掉。

样例怎么来的见 tests/fixtures/object_level/_build_sample.py（夹具模块都带 opp 前缀，不和 ontology 夹具重名）：
五张合成资产各过一遍真实引擎、各出一份资产说明书，再按本体的方式拼成对象语义模型
（定义 / 属性 / 组成部分 / 关系 / 动作 / 数据映射；连接的证据取自引擎的真实产出，跨表检查在 sqlite 假库上真跑）。

这里锁住：
    资产这一层    五张表的说明书都是已验证（0 缺口 0 提醒）；对象级依赖的引擎事实都在
    只存关系      模型里没有取数路径；关系与动作用名字互相引用、不设编号；引用（键的列、检查、动作、组成部分）都能落地
    类型不设限    关系的类型（kind）是模型自己起的名字，没有枚举
    挂接事实      主表里对象键唯一、方案和预测里不唯一；审批表回写的键、方案表的客户号副本标成失效
    数据检查      结论是设计出来的那几个（含故意埋的不成立）；基数按数据写，不是想当然的 1..N
    视图          object_model.html 由 object_model.json 渲染，不残留占位符，不带编号和口语说法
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
        assert [r["kind"] for r in m["relations"]] == ["组合", "组合", "来源", "关联", "关联", "关联"]
        assert [r["name"] for r in m["relations"]] == ["包含方案", "包含预测", "来源于审批单", "属于客户", "针对产品", "由客户经理负责"]
        assert [a["name"] for a in m["actions"]][:2] == ["审批通过并转化", "直接创建"]
        assert not any("id" in r for r in m["relations"]) and not any("id" in a for a in m["actions"])   # 按名字引用，不设编号
        assert not any("path" in k or "sql_template" in k for k in m) and "路径" in m["notes"][0]

    def test_relation_kinds_are_free_text(self, built):
        """关系类型不设枚举：样例里的三种只是模型起的名字；视图按关键词挑线型，认不出的按关联画。"""
        m = built[3]
        assert all(isinstance(r["kind"], str) and r["kind"] for r in m["relations"])
        tpl = (FIX / "object_model_view.html").read_text(encoding="utf-8")
        for token in ("function style(r)", "return 'association'", "composition", "derivation"):
            assert token in tpl, token
        assert "KINDS" not in tpl and "ALLOWED" not in tpl.replace("ALLOWED_", "")  # 视图里也没有一份"允许的类型"清单

    def test_identity_and_attachment(self, built):
        _, assets, _, m = built
        o = m["object"]
        assert o["name"] == "机会点" and o["source"] == INFO and o["key"] == {"name": "机会点编号", "column": "opp_id"} and o["count"] == 120
        assert o["grain"] == "每个机会点一行"
        uniq = {x["asset"]: x["unique"] for x in o["identity_in"]}
        assert uniq == {INFO: True, PLAN: False, FCST: False, APPL: True}
        for x in o["identity_in"]:
            assert set(x["columns"]) <= _columns(assets, x["asset"]) and x["how"]
        main = next(s for s in m["sources"] if s["role"] == "主数据源")
        assert main["asset"] == INFO and main["anchor"] == ["opp_id"] and main["anchor_unique"]
        assert [s["role"] for s in m["sources"]] == ["主数据源", "组成部分的数据源", "组成部分的数据源", "关联对象的数据源", "关联对象的数据源"]
        assert all(s["grain"] for s in m["sources"])
        assert [s["asset"] for s in m["sources"]] == [INFO, PLAN, FCST, APPL, CUST]
        for name in (INFO, PLAN, FCST, APPL):                 # 对象自己的四张表，说明书里"关于谁"都要带上机会点
            assert "机会点" in assets[name][1]["row"]["subject"]
        assert [s["name"] for s in o["state"]] == ["阶段", "结果"] and all(s["flow"] for s in o["state"])
        assert o["state"][1]["flow"] == "进行中 → 已赢 | 已输"                       # 分叉的流转也写成一行
        assert o["classifications"][0]["values"] == [{"value": "审批转化", "count": 58}, {"value": "直接创建", "count": 62}]

    def test_every_reference_resolves(self, built):
        _, assets, checks, m = built
        check_ids = {c["id"] for c in checks}
        rels = {r["name"] for r in m["relations"]}
        acts = {a["name"] for a in m["actions"]}
        parts = {p["name"] for p in m["parts"]}
        known = set(assets)
        assert len(rels) == len(m["relations"]) and len(acts) == len(m["actions"])      # 名字是引用的键，不能重

        def source_ok(s, where):
            assert s["asset"] in known and s["column"] in _columns(assets, s["asset"]), where
            assert s["family"] in _families(assets, s["asset"]), where

        for g in m["properties"]:
            for it in g["items"]:
                source_ok(it["source"], it["name"])
                for c in it["copies"]:
                    assert c["asset"] in known and c["family"] in _families(assets, c["asset"]), it["name"]
        for p in m["parts"]:
            assert p["source"] in known and p["name"] in {r["to"] for r in m["relations"]}   # 每个组成部分都有关系把它挂在对象上
            assert set(p["key"] + p["attach_key"]) <= _columns(assets, p["source"])
            for it in p["properties"]:
                source_ok(it["source"], f"{p['name']}.{it['name']}")
            for c in p["carried_copies"]:
                assert set(c["columns"]) <= _columns(assets, c["asset"])
        for r in m["relations"]:
            n = r["name"]
            assert r["from"] == "机会点" and r["evidence"] and r["multiplicity"]["from"] and r["multiplicity"]["to"], n
            assert set(r["checks"]) <= check_ids and {e["level"] for e in r["evidence"]} <= {"ETL 加工中已关联", "血缘同源", "数据检查", "静态事实"}, n
            for ref in (r.get("produced_by"), r.get("changed_by")):
                assert not ref or ref in acts, n
            for k in r["keys"]:
                assert k["from"]["asset"] in known and k["from"]["column"] in _columns(assets, k["from"]["asset"]), n
                if k.get("to"):
                    assert k["to"]["asset"] in known and k["to"]["column"] in _columns(assets, k["to"]["asset"]), n
                assert k.get("reliable", True) in (True, False) and (k.get("reliable", True) or (k.get("note") and k.get("issue"))), n
            if r.get("target") and not r["target"]["known"]:
                assert len(r["keys"]) == 1 and r["target"]["note"], n
        for a in m["actions"]:
            assert a["effect"] and a["acts_on"] in ({"机会点"} | parts) and a["basis"] in ("事件记录", "状态快照", "数据推断"), a["name"]
            assert set(a["checks"]) <= check_ids
            for rec in a["recorded_in"]:
                assert rec["asset"] in known and set(rec["columns"]) <= _columns(assets, rec["asset"]), a["name"]
        for i in m["issues"]:
            assert i["evidence"] and set(i["affects"]) <= (rels | acts)
        for s in m["sources"]:
            f = s["feeds"]
            assert s["asset"] in known and set(s["anchor"]) <= _columns(assets, s["asset"])
            assert set(f) == {"object", "properties", "parts", "relations", "actions"}
            assert set(f["relations"]) <= rels and set(f["actions"]) <= acts and set(f["parts"]) <= parts and f["properties"] >= 0

    def test_checks_show_what_was_planted(self, built):
        _, _, checks, m = built
        holds = {c["id"]: c["holds"] for c in checks}
        assert holds == {"O001": True, "O002": True, "O003": False, "O004": True, "O005": True, "O006": True,
                         "O007": False, "O008": None, "O009": False, "O010": False}
        values = {c["id"]: c["values"] for c in checks}
        assert values["O003"]["orphan_cnt"] == 3 and values["O007"]["diff_cnt"] == 16      # 故意埋的两处
        assert values["O006"]["multi_cnt"] == 3 and values["O005"]["blank_cnt"] == 62
        assert values["O009"]["no_plan_cnt"] == 28 and values["O010"]["no_fcst_cnt"] == 10  # 数据说了：不是每个机会点都有方案和预测
        verified = {r["name"]: r["verified"] for r in m["relations"]}
        assert verified == {"包含方案": "data", "包含预测": "data_warn", "来源于审批单": "data", "属于客户": "data",
                            "针对产品": "static", "由客户经理负责": "static"}
        by = {r["name"]: r for r in m["relations"]}
        assert by["包含方案"]["multiplicity"] == {"from": "1", "to": "0..N"} and by["包含预测"]["multiplicity"] == {"from": "0..1", "to": "0..N"}
        r04 = by["属于客户"]
        assert r04["keys"][0]["reliable"] is True and r04["keys"][1]["reliable"] is False      # 方案表的客户号副本
        r03 = by["来源于审批单"]
        assert r03["keys"][1]["reliable"] is False and r03["keys"][1]["issue"] == "回写仅记首个"   # 审批表回写
        inferred = [a["name"] for a in m["actions"] if a["basis"] == "数据推断"]
        assert inferred == ["客户转派"] and {i["kind"] for i in m["issues"]} == {"引用悬空", "冗余副本失效", "回写不完整"}


class TestViewAndRepo:
    def test_html_is_rendered_from_the_json(self, built):
        _, _, _, model = built
        html = (SAMPLE / "object_model.html").read_text(encoding="utf-8")
        tpl = (FIX / "object_model_view.html").read_text(encoding="utf-8")
        assert tpl.count("__PAYLOAD__") == 1 and "const DATA = JSON.parse" in tpl
        assert "__PAYLOAD__" not in html
        payload = json.loads(re.search(r'<script type="application/json" id="payload">(.*?)</script>', html, re.S).group(1))
        assert payload["model"] == model and set(payload["assets"]) == {a["name"] for a in ASSETS}
        for tab in ("概览", "对象定义", "属性", "关系", "动作", "数据映射"):            # 标签页由脚本渲染，查模板里的清单
            assert f", '{tab}'" in tpl, tab
        for gone in ("来龙去脉", "对不上的地方", "用哪列认出对象", "只记了当前值", "数据推断</", "r.id", "a.id"):   # 不留编号和口语说法
            assert gone not in tpl, gone
        assert "marker-start" in tpl or "S.diamond" in tpl                                 # 组合线：菱形在整体一方
        for token in ("multiplicity", "keyText", "relChips", "«${st}»"):
            assert token in tpl, token

    def test_committed_sample_matches_a_fresh_build(self, built):
        """仓库里的样例就是现在这套代码和夹具生成的；改了任何一边都要重新生成。"""
        committed = json.loads((SAMPLE / "object_model.json").read_text(encoding="utf-8"))
        assert committed == built[3]
