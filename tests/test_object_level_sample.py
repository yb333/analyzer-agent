"""对象级语义模型样例（机会点这组表的网）的不变量——样例由两个技能的真实流程生成，不能悄悄烂掉。

样例怎么来的见 tests/fixtures/object_level/_build_sample.py（夹具模块都带 opp 前缀，不和 ontology 夹具重名）：
五张合成资产各过一遍真实引擎、资产本体技能出资产说明书（_reference_manuals：我充当模型）→ 对象本体技能 prepare
（只给网目录，自动认出下面的资产目录）→ 我一块一块 put 对象块与指向（_reference_model，静态版）→ check 起草指向检查
→ 在 sqlite 假库上真跑、按编号记、看了结果把机会点那一条按阈值重记 + 我自己的 7 笔检查 → 我按数据改模型 → check → render。

docs/samples/object_level 本身就是一个网目录：object_model.* 在根，五张表的资产目录是它的直接子文件夹。

这里锁住：
    资产这一层    五张表的说明书都是已验证（0 缺口 0 提醒）；对象级依赖的引擎事实都在
    与仓库一致    docs/samples/object_level 里的东西等于现场重建的结果（模型 md / json / html、各表的说明书）
    只存指向      模型里没有取数路径；对象与动作用名字引用、不设编号；边、直连、悬空都是工具从指向推出来的
    数据说话      埋的三处问题被查出；"28 个机会点没方案、10 个没预测"让成员说明里写的是事实；
                  静态版里想当然的"每个机会点都有方案"被数据改掉；数据推断出来的「客户转派」只在数据版里有；
                  预测表 3 行孤儿让那条指向成了"含告警"而不是"验证通过"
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


def om_objects(built, static):
    """静态版里各对象的状态（工具按指向检查算，静态版一笔都没验）。"""
    import object_model as om
    return om.check_model(static, built["facts"], None)["objects"]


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
            base = SAMPLE / name                                  # 资产目录是网目录的直接子文件夹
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

    def test_view_template_lives_in_the_skill(self):
        assert TEMPLATE.exists() and not (FIX / "object_model_view.html").exists()
        tpl = TEMPLATE.read_text(encoding="utf-8")
        assert tpl.count("__PAYLOAD__") == 1 and "const DATA = JSON.parse" in tpl


class TestTheModelItself:
    def test_it_stores_pointers_not_paths_or_ids_and_the_tool_derives_the_rest(self, built):
        m = built["model"]
        assert set(m) == {"schema_version", "objects", "actions", "issues", "notes"} and m["schema_version"] == "2.0"
        assert [o["name"] for o in m["objects"]] == ["机会点", "客户", "审批单", "产品", "客户经理", "区域"]
        assert not any("id" in o for o in m["objects"]) and not any("id" in a for a in m["actions"])
        for o in m["objects"]:
            assert set(o) >= {"name", "definition", "source", "key", "members", "pointers"} and not ({"edges", "direct", "verification"} & set(o))
        assert not any(k in json.dumps(m) for k in ('"path"', "sql_template", '"verified"', '"verification"'))   # 边、直连、验证状态都是工具推的
        assert "路径在提问时现算" in m["notes"][0] and "边只到主表" in m["notes"][1]
        full = built["full"]
        assert len(full["edges"]) == 7 and len(full["nodes"]) == 5 and full["direct_joins"]["机会点"] == [PLAN, FCST, APPL]

    def test_objects_are_circles_and_pointers_are_the_fabric(self, built):
        m = built["model"]
        obj = {o["name"]: o for o in m["objects"]}
        assert obj["机会点"]["source"] == INFO and obj["机会点"]["key"] == {"name": "机会点编号", "column": "opp_id"}
        assert [x["asset"] for x in obj["机会点"]["members"]] == [INFO, PLAN, FCST] and obj["机会点"]["count"] == 120
        assert [(p["asset"], p["column"], p["role"]) for p in obj["机会点"]["pointers"]] == [
            (PLAN, "opp_id", "所属机会点"), (FCST, "opp_id", "所属机会点"), (APPL, "opp_id", "转化后的机会点")]
        assert [(p["asset"], p["column"], p["role"]) for p in obj["客户"]["pointers"]] == [
            (INFO, "cust_id", "所属客户"), (PLAN, "cust_id", "建方案时的客户"), (APPL, "cust_id", "申请客户")]
        assert obj["审批单"]["source"] == APPL and obj["审批单"]["pointers"][0]["column"] == "apply_no"
        for dangling in ("产品", "客户经理", "区域"):                              # 没有主表的对象：只有指向它的列
            assert obj[dangling]["source"] is None and obj[dangling]["members"] == [] and len(obj[dangling]["pointers"]) >= 1
        assert [(p["asset"], p["role"]) for p in obj["客户经理"]["pointers"]] == [(INFO, "机会点的客户经理"), (CUST, "客户的客户经理")]   # 一个身份、两个角色
        assert [s["name"] for s in obj["机会点"]["state"]] == ["阶段", "结果"] and obj["机会点"]["state"][1]["flow"] == "进行中 → 已赢 | 已输"
        assert obj["机会点"]["classifications"][0]["values"] == [{"value": "审批转化", "count": 58}, {"value": "直接创建", "count": 62}]

    def test_data_spoke_and_the_model_listened(self, built):
        model, static, checks, full = built["model"], built["static"], built["evidence"]["checks"], built["full"]
        holds = {c["id"]: c["holds"] for c in checks}
        assert holds == {"O001": True, "O002": True, "O003": True, "O004": True, "O005": True, "O006": True, "O007": False,
                         "O008": None, "O009": False, "O010": False}
        assert [c["kind"] for c in checks[:3]] == ["指向检查"] * 3 and checks[0]["claim"] == "all(match_rate >= 0.99)"
        states = {(o["name"], p["asset"]): p["verification"] for o in full["objects"] for p in o["pointers"]}
        assert states[("机会点", FCST)] == "data_warn" and states[("机会点", PLAN)] == "data"      # 3 行孤儿：含告警，不是验证通过
        assert {o["name"]: o["status"] for o in full["objects"]} == {"机会点": "verified", "客户": "verified", "审批单": "verified",
                                                                    "产品": "dangling", "客户经理": "dangling", "区域": "dangling"}
        static_states = {o["name"]: o["status"] for o in om_objects(built, static)}
        assert static_states == {"机会点": "draft", "客户": "draft", "审批单": "draft", "产品": "dangling", "客户经理": "dangling", "区域": "dangling"}
        assert [a["name"] for a in model["actions"] if a["basis"] == "数据推断"] == ["客户转派"]
        assert "客户转派" not in [a["name"] for a in static["actions"]] and static["issues"] == []
        assert {i["kind"] for i in model["issues"]} == {"引用悬空", "冗余副本失效", "回写不完整"}
        assert "28 个没有" in model["objects"][0]["members"][1]["note"]            # 数据版才写得出：静态版里我想当然地以为都有
        assert "3 行挂不到机会点" in model["objects"][0]["pointers"][1]["notes"][0]
