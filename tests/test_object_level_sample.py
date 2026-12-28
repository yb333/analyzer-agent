"""对象级语义模型样例（机会点）的不变量——样例由两个技能的真实流程生成，不能悄悄烂掉。

样例怎么来的见 tests/fixtures/object_level/_build_sample.py（夹具模块都带 opp 前缀，不和 ontology 夹具重名）：
五张合成资产各过一遍真实引擎、资产本体技能出资产说明书（_reference_manuals：我充当模型）→ 对象本体技能 prepare
（只给对象目录，自动认出下面的资产目录）→ 我写模型（_reference_model，静态版）→ 关联列画像 + 模型自己的检查在 sqlite 假库上真跑 → 我按数据改模型 → check → render。

docs/samples/object_level 本身就是一个对象目录：object_model.* 在根，五张表的资产目录是它的直接子文件夹。

这里锁住：
    资产这一层    五张表的说明书都是已验证（0 缺口 0 提醒）；对象级依赖的引擎事实都在
    与仓库一致    docs/samples/object_level 里的东西等于现场重建的结果（模型 md / json / html、各表的说明书）
    只存关系      模型里没有取数路径；关系与动作不设编号；关系类型是自由文本
    数据说话      埋的三处问题被查出；"28 个机会点没方案、10 个没预测"让两条关系的基数是 0..N 而不是 1..N；
                  静态版里想当然的 1..N 被数据改掉；数据推断出来的「客户转派」只在数据版里有
运行:
    pytest tests/test_object_level_sample.py -v
"""

import json
import re
from pathlib import Path

import pytest

import ontology_manual as oam
import ontology_view as oav

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FIX = PROJECT_ROOT / "tests" / "fixtures" / "object_level"
SAMPLE = PROJECT_ROOT / "docs" / "samples" / "object_level"
TEMPLATE = PROJECT_ROOT / "dws-object-ontology" / "references" / "templates" / "object_model_view.html"
INFO, PLAN, FCST, APPL, CUST = "DWB_OPP_INFO_D", "DWB_OPP_PLAN_D", "DWB_OPP_FCST_M", "DWB_OPP_APPROVAL_D", "DIM_CUSTOMER"


@pytest.fixture(scope="module")
def built(opp_built):
    return opp_built


def _origin(d, col):
    return {f"{p['table']}.{p['field']}" for f in d["fields"] if f["name"] == col for p in f["physical_sources"]}


def _no_time(obj):
    """去掉生成时间再比（每次生成都不同）。"""
    if isinstance(obj, dict):
        return {k: _no_time(v) for k, v in obj.items() if k not in ("generated_at", "logged_at")}
    if isinstance(obj, list):
        return [_no_time(x) for x in obj]
    return obj


def _norm_md(text: str) -> str:
    return re.sub(r"生成时间 \d{4}-\d\d-\d\d \d\d:\d\d(:\d\d)?", "生成时间 <T>", text)


class TestAssetLayer:
    def test_five_assets_each_a_verified_manual(self, built):
        assets = built["assets"]
        assert sorted(assets) == sorted([INFO, PLAN, FCST, APPL, CUST])
        for name, (d, m, r) in assets.items():
            assert r["status"] == "verified" and not r["gaps"] and not r["reminders"], name
            assert len(m["catalog"]["groups"]) >= 4 and m["asset"] == name

    def test_engine_facts_the_object_layer_relies_on(self, built):
        """对象级的证据来自这里：主表与客户、方案与机会点在加工 SQL 里就关联；方案的机会点名称与主表同源，客户号不同源。"""
        assets = built["assets"]
        info, plan = assets[INFO][0], assets[PLAN][0]
        assert info["relations"][0]["left"]["column"] == "cust_id" and info["relations"][0]["right"]["table"] == "ods.ods_cust_info"
        assert plan["relations"][0]["left"]["table"] == "ods.ods_opp_plan" and plan["relations"][0]["right"]["table"] == "ods.ods_opp_info"
        assert assets[FCST][0]["relations"] == [] and assets[APPL][0]["relations"] == []
        assert _origin(info, "opp_name") == _origin(plan, "opp_name") == {"ods.ods_opp_info.opp_name"}
        assert _origin(info, "cust_id") == {"ods.ods_opp_info.cust_id"} and _origin(plan, "cust_id") == {"ods.ods_opp_plan.cust_id"}
        assert _origin(info, "opp_id") != _origin(assets[FCST][0], "opp_id")


class TestCommittedSample:
    def test_committed_model_equals_a_fresh_build(self, built):
        """仓库里的样例就是现在这套代码和夹具跑出来的；改了任何一边都要重新生成。"""
        assert _norm_md((SAMPLE / "object_model.md").read_text(encoding="utf-8")) == \
            _norm_md((built["root"] / "object_model.md").read_text(encoding="utf-8"))
        committed = json.loads((SAMPLE / "object_model.json").read_text(encoding="utf-8"))
        assert _no_time(committed) == _no_time(built["full"])
        html = (SAMPLE / "object_model.html").read_text(encoding="utf-8")
        payload = json.loads(re.search(r'<script type="application/json" id="payload">(.*?)</script>', html, re.S).group(1))
        assert _no_time(payload["model"]) == _no_time(built["full"]) and set(payload["assets"]) == set(built["assets"])
        assert "__PAYLOAD__" not in html and "样例" not in html.split("<script")[0]

    def test_committed_asset_manuals_equal_a_fresh_build(self, built):
        for name, (d, m, r) in built["assets"].items():
            base = SAMPLE / name                                  # 资产目录是对象目录的直接子文件夹
            committed = json.loads((base / "asset_manual.json").read_text(encoding="utf-8"))
            assert _no_time(committed) == _no_time(oam.materialize(m, d)), name
            assert _norm_md((base / "asset_manual.md").read_text(encoding="utf-8")) == _norm_md(oam.render_manual(m, d)), name
            html = (base / "asset_manual.html").read_text(encoding="utf-8")
            assert "__PAYLOAD__" not in html and _no_time(json.loads(re.search(
                r'<script type="application/json" id="payload">(.*?)</script>', html, re.S).group(1))) == _no_time(committed), name
            assert (base / "summary.md").read_text(encoding="utf-8") == oav.render_dossier(d), name

    def test_published_files(self):
        assert sorted(p.name for p in SAMPLE.iterdir() if p.is_file()) == ["object_model.html", "object_model.json", "object_model.md"]
        assert sorted(p.name for p in SAMPLE.iterdir() if p.is_dir()) == sorted([INFO, PLAN, FCST, APPL, CUST])
        for asset in (INFO, PLAN, FCST, APPL, CUST):
            assert sorted(p.name for p in (SAMPLE / asset).iterdir()) == [
                "asset_manual.html", "asset_manual.json", "asset_manual.md", "summary.md"], asset
        assert not (SAMPLE / "_internal").exists(), "过程件不进仓库"
        assert not (SAMPLE / "assets").exists(), "样例目录本身就是一个对象目录：资产目录直接在它下面，不再隔一层"

    def test_view_template_lives_in_the_skill(self):
        assert TEMPLATE.exists() and not (FIX / "object_model_view.html").exists()
        tpl = TEMPLATE.read_text(encoding="utf-8")
        assert tpl.count("__PAYLOAD__") == 1 and "const DATA = JSON.parse" in tpl


class TestTheModelItself:
    def test_it_stores_relations_and_actions_but_no_paths_or_ids(self, built):
        m = built["model"]
        assert set(m) == {"schema_version", "object", "properties", "parts", "relations", "actions", "sources", "issues", "notes"}
        assert [r["kind"] for r in m["relations"]] == ["组合", "组合", "来源", "关联", "关联", "关联"]
        assert [r["name"] for r in m["relations"]] == ["包含方案", "包含预测", "来源于审批单", "属于客户", "针对产品", "由客户经理负责"]
        assert not any("id" in r for r in m["relations"]) and not any("id" in a for a in m["actions"])
        assert not any("path" in k or "sql_template" in k for k in m) and "路径" in m["notes"][0]
        assert "verified" not in json.dumps(m) and "verification" not in json.dumps(m)   # 验证状态由工具算，模型不写

    def test_identity_and_attachment(self, built):
        o = built["model"]["object"]
        assert o["name"] == "机会点" and o["source"] == INFO and o["key"] == {"name": "机会点编号", "column": "opp_id"}
        assert o["count"] == 120 and o["grain"] == "每个机会点一行"
        uniq = {x["asset"]: x["unique"] for x in o["identity_in"]}
        assert uniq == {INFO: True, PLAN: False, FCST: False, APPL: True}
        assert [s["role"] for s in built["model"]["sources"]] == ["主数据源", "组成部分的数据源", "组成部分的数据源",
                                                                 "关联对象的数据源", "关联对象的数据源"]
        assert [s["name"] for s in o["state"]] == ["阶段", "结果"] and o["state"][1]["flow"] == "进行中 → 已赢 | 已输"
        assert o["classifications"][0]["values"] == [{"value": "审批转化", "count": 58}, {"value": "直接创建", "count": 62}]

    def test_data_spoke_and_the_model_listened(self, built):
        model, static, checks = built["model"], built["static"], built["evidence"]["checks"]
        holds = {c["id"]: c["holds"] for c in checks}
        assert holds == {"O001": True, "O002": True, "O003": False, "O004": True, "O005": True, "O006": True, "O007": True,
                         "O008": False, "O009": None, "O010": False, "O011": False}
        rel = {r["name"]: r for r in model["relations"]}
        assert rel["包含方案"]["multiplicity"] == {"from": "1", "to": "0..N"} and rel["包含预测"]["multiplicity"] == {"from": "0..1", "to": "0..N"}
        assert {r["name"]: r["multiplicity"]["to"] for r in static["relations"] if r["name"] in ("包含方案", "包含预测")} == {
            "包含方案": "1..N", "包含预测": "1..N"}                                     # 静态版里是想当然的 1..N
        assert rel["属于客户"]["keys"][1]["reliable"] is False and rel["属于客户"]["keys"][1]["issue_on"] == "from"
        assert rel["来源于审批单"]["keys"][1]["reliable"] is False and rel["来源于审批单"]["keys"][1]["issue"] == "回写仅记首个"
        assert [a["name"] for a in model["actions"] if a["basis"] == "数据推断"] == ["客户转派"]
        assert "客户转派" not in [a["name"] for a in static["actions"]] and static["issues"] == []
        assert {i["kind"] for i in model["issues"]} == {"引用悬空", "冗余副本失效", "回写不完整"}
        assert "28 个机会点没有方案" in " ".join(rel["包含方案"]["evidence"]) and "10 个机会点没有预测" in " ".join(rel["包含预测"]["evidence"])
