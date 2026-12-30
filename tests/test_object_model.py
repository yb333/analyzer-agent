"""对象语义模型（网）的结构、合并、提醒、推导、渲染（object_model，对象本体技能 dws-object-ontology）测试。

模型由模型一块一块写；工具只守两条底线、其余只提醒，再从指向推出边、直连、悬空。这里锁住：
    结构同源        说明文档、骨架、形状检查都从 SPEC 生成；骨架只预填显而易见的对象块（有别的表指着的老家）与指向（同名且只有一个老家）
    一块一块合并    put_block：同名对象替换、其余追加；动作 / 问题 / 说明整体替换；块里重名、空块报错
    每张表都有归属   输入的每张表都要恰好归进一个对象的 members；名字引用要能落地（表、列、对象、动作名），对象名不能重，
                    一列只能指向一个对象；主表的键要在主表的粒度键里；每张表的说明书都要已验证——做不到是缺口
    查没查数据如实   指向的状态由工具按指向检查算；对象升到「已验证」要求主表的说明书已验证、指进来的指向都验过（通过 / 阈值内 / 标了失效）；
                    没对上又没交代是缺口；写了 data 的其它信息要引用有结论的检查
    推导            边只到主表、一个表对一个对象一条；同一个对象的任意两组键可直连；没有主表的对象悬空、不画边
    渲染            json / html 同源（不出 Markdown，报告打到屏幕）；跨表事实全文、检查报告、画像脚本与黄金一致；模型写得再不规范也不抛
运行:
    pytest tests/test_object_model.py -v
"""

import copy
import json
import re
from pathlib import Path

import pytest

import object_checks as oc
import object_model as om
import object_view as ov

EXPECTED = Path(__file__).resolve().parent / "fixtures" / "object_level" / "expected"
INFO, PLAN, FCST, APPL, CUST = "DWB_OPP_INFO_D", "DWB_OPP_PLAN_D", "DWB_OPP_FCST_M", "DWB_OPP_APPROVAL_D", "DIM_CUSTOMER"


def _norm(text: str) -> str:
    return re.sub(r"生成时间[： ]\d{4}-\d\d-\d\d \d\d:\d\d(:\d\d)?", "生成时间 <T>", text)


def _obj(model, name):
    return next(o for o in model["objects"] if o["name"] == name)


def _drop(model, name):
    return {**model, "objects": [o for o in model["objects"] if o["name"] != name]}


@pytest.fixture(scope="module")
def built(opp_built):
    return opp_built


class TestSpecIsTheSingleSource:
    def test_doc_and_skeleton_come_from_one_definition(self, built):
        doc, sk = om.model_schema_doc(), om.model_skeleton(built["facts"])
        for path, *_ in om.TOP_SPEC:
            assert f"`{path}`" in doc, path
        for path, *_ in om.OBJECT_SPEC:
            assert f"`objects[].{path}`" in doc, path
        assert set(sk) == {"schema_version", *(_p for _p, _k, *_r in om.TOP_SPEC[1:])} | set()
        assert sk["schema_version"] == om.MODEL_SCHEMA_VERSION == "2.2" and sk["actions"] == sk["issues"] == sk["notes"] == []
        for o in sk["objects"]:
            for path, kind, req, _doc in om.OBJECT_SPEC:
                parent, key = om._locate(o, path)
                assert parent is not None and key in parent, (o["name"], path)        # 骨架把每一项都摆好

    def test_skeleton_prefills_only_the_obvious(self, built):
        """老家被别的表指着的才预填对象块；指向只预填同名、而且全库只有一个老家的；没被指着的老家（方案）不预填。"""
        sk = om.model_skeleton(built["facts"])
        assert [o["name"] for o in sk["objects"]] == ["客户", "机会点", "机会点审批单"]
        cust = sk["objects"][0]
        assert cust["source"] == CUST and cust["key"] == {"name": "客户ID", "column": "cust_id"} and cust["count"] == 60
        assert cust["members"] == [{"asset": CUST, "role": "主表", "note": ""}]
        assert [(p["asset"], p["column"], p["role"]) for p in cust["pointers"]] == [(INFO, "cust_id", "客户ID"), (APPL, "cust_id", "客户ID"), (PLAN, "cust_id", "客户ID")]
        assert all(p["reliable"] is True and p["issue"] == "" for p in cust["pointers"])
        assert "INNER JOIN" in cust["pointers"][0]["evidence"][0] and cust["pointers"][1]["evidence"] == ["同名"]
        assert "候选指向见跨表事实" in cust["evidence"][0] and cust["definition"].startswith("这是关于「客户」的当前态表")

    def test_schema_doc_is_the_golden(self):
        assert om.model_schema_doc() == (EXPECTED / "schema.md").read_text(encoding="utf-8")
        doc = om.model_schema_doc()
        for must in ("先找锚", "再归表", "后起名", "一张表只归一个对象", "source` 写 null", "指向同一对象的表各自一条边到主表",
                     "每张表都有归属，且依据是校验过的", "查没查数据要如实", "不存取数路径", "先试算再落账", "指向同一对象的表各自一条边到主表"):
            assert must in doc, must

    def test_expected_dir_contents(self):
        assert sorted(p.name for p in EXPECTED.iterdir()) == [
            "facts.txt", "profile.sql", "schema.md", "verification_report.txt"]            # 只有 stdout 文本 + 脚本的黄金，没有交付物 md


class TestPutBlock:
    def test_objects_merge_by_name_and_the_rest_is_replaced(self, built):
        model, _ = om.put_block(om.empty_model(), {"object": {"name": "甲", "definition": "d", "source": None, "key": {}, "members": []}})
        model, placed = om.put_block(model, {"object": {"name": "乙", "definition": "d", "source": None, "key": {}, "members": []}})
        assert [o["name"] for o in model["objects"]] == ["甲", "乙"] and "对象 甲、乙" not in placed and "对象 乙" in placed
        model, placed = om.put_block(model, {"object": {"name": "甲", "definition": "改", "source": None, "key": {}, "members": []}})
        assert [o["name"] for o in model["objects"]] == ["甲", "乙"] and _obj(model, "甲")["definition"] == "改"    # 同名替换、位置不动
        model, placed = om.put_block(model, {"objects": [{"name": "丙"}, {"name": "丁"}, {"name": ""}, "不是对象"]})
        assert [o["name"] for o in model["objects"]] == ["甲", "乙", "丙", "丁"]
        model, placed = om.put_block(model, {"actions": [{"name": "a"}], "issues": "不是数组", "notes": ["n"]})
        assert [a["name"] for a in model["actions"]] == ["a"] and model["issues"] == [] and model["notes"] == ["n"]
        assert model["schema_version"] == "2.2" and "actions 1 条" in placed and "notes 1 条" in placed

    def test_bad_blocks_are_rejected(self, built):
        model = om.empty_model()
        with pytest.raises(ValueError, match="重复"):
            om.put_block(model, {"objects": [{"name": "甲"}, {"name": "甲"}]})
        with pytest.raises(ValueError, match="没有可合并的内容"):
            om.put_block(model, {"object": {}})
        with pytest.raises(ValueError, match="没有可合并的内容"):
            om.put_block(model, "不是块")
        with pytest.raises(ValueError, match="没有可合并的内容"):
            om.put_block(model, {"schema_version": "1.0"})

    def test_reference_model_is_its_blocks_put_together(self, built):
        from _reference_model import reference_blocks
        model = om.empty_model()
        for block in reference_blocks(built["model"]):
            model, _ = om.put_block(model, block)
        assert model == built["model"]


class TestEveryTableHasAHome:
    def test_reference_model_gives_every_table_exactly_one_home(self, built):
        r = om.check_model(built["model"], built["facts"], built["evidence"])
        member_of = r["network"]["member_of"]
        assert member_of == {INFO: ["机会点"], PLAN: ["机会点"], FCST: ["机会点"], APPL: ["审批单"], CUST: ["客户"]}

    def test_a_table_without_a_home_or_with_two_is_a_gap(self, built):
        model = built["model"]
        r = om.check_model(_drop(model, "客户"), built["facts"], None)
        assert any("表 DIM_CUSTOMER 没有归属" in g["message"] and g["where"] == "objects.members" for g in r["gaps"])
        two = copy.deepcopy(model)
        _obj(two, "审批单")["members"].append({"asset": INFO, "role": "重复"})
        r = om.check_model(two, built["facts"], None)
        assert any("DWB_OPP_INFO_D 归进了多个对象：机会点、审批单" in g["message"] for g in r["gaps"])

    @pytest.mark.parametrize("where, edit, needle", [
        ("pointers", lambda o: o["pointers"].append({"asset": "NOPE", "column": "cust_id"}), "引用了没登记的表 'NOPE'"),
        ("pointers", lambda o: o["pointers"].append({"asset": INFO, "column": "nope"}), "DWB_OPP_INFO_D 里没有列 'nope'"),
        ("pointers", lambda o: o["pointers"].append({"asset": INFO, "column": "opp_id"}), "这一列是对象「机会点」主表的键"),
        ("members", lambda o: o["members"].append({"asset": "NOPE"}), "引用了没登记的表 'NOPE'"),
        ("source", lambda o: o.update(source="NOPE"), "引用了没登记的表 'NOPE'"),
    ])
    def test_a_name_that_does_not_resolve_is_a_gap(self, built, where, edit, needle):
        model = copy.deepcopy(built["model"])
        edit(_obj(model, "客户"))
        gaps = [g["message"] for g in om.check_model(model, built["facts"], None)["gaps"]]
        assert any(needle in g for g in gaps), (needle, gaps)

    def test_the_same_pointer_twice_in_one_block_is_only_a_reminder(self, built):
        model = copy.deepcopy(built["model"])
        _obj(model, "客户")["pointers"].append({"asset": INFO, "column": "cust_id"})
        r = om.check_model(model, built["facts"], None)
        assert not r["gaps"] and any("在这一块里重复了" in x["message"] for x in r["reminders"])

    def test_actions_and_issues_must_point_at_real_names(self, built):
        model = copy.deepcopy(built["model"])
        model["actions"].append({"name": "x", "acts_on": "没这个对象"})
        model["issues"].append({"kind": "k", "text": "t", "affects": ["没这个对象"], "evidence": ["O001"]})
        gaps = [g["message"] for g in om.check_model(model, built["facts"], built["evidence"])["gaps"]]
        assert any("动作「x」作用于的 '没这个对象' 既不是对象名也不是表名" in g for g in gaps)
        assert any("影响到的 '没这个对象' 不是对象名" in g for g in gaps)

    @pytest.mark.parametrize("label", ["对象", "动作"])
    def test_names_are_keys_so_they_cannot_repeat(self, built, label):
        model = copy.deepcopy(built["model"])
        if label == "对象":
            model["objects"].append(copy.deepcopy(_obj(model, "客户")))
        else:
            model["actions"].append({**copy.deepcopy(model["actions"][0])})
        assert any(f"{label}名重复" in g["message"] for g in om.check_model(model, built["facts"], None)["gaps"])

    def test_object_key_must_be_a_column_in_the_home_tables_grain(self, built):
        model = copy.deepcopy(built["model"])
        _obj(model, "客户")["key"] = {"name": "x", "column": "cust_name"}
        gaps = [g["message"] for g in om.check_model(model, built["facts"], None)["gaps"]]
        assert any("标识列 cust_name 不在主表 DIM_CUSTOMER 的粒度键里" in g for g in gaps)
        _obj(model, "客户")["key"] = {"name": "x", "column": ""}
        assert any("有主表 DIM_CUSTOMER 却没写标识列" in g["message"] for g in om.check_model(model, built["facts"], None)["gaps"])


class TestUpstreamGate:
    def test_an_unverified_manual_upstream_is_a_gap(self, built):
        facts = {**built["facts"], "assets": [{**a, "status": "draft"} if a["name"] == CUST else a for a in built["facts"]["assets"]]}
        r = om.check_model(built["model"], facts, built["evidence"])
        assert any("表 DIM_CUSTOMER 的资产说明书还没验证（draft）" in g["message"] for g in r["gaps"])
        assert r["status"] == "draft" and next(o for o in r["objects"] if o["name"] == "客户")["status"] == "draft"


class TestDataHonesty:
    def test_static_model_is_a_draft_until_the_pointers_are_checked(self, built):
        r = om.check_model(built["static"], built["facts"], None)
        assert r["status"] == "draft" and not r["gaps"] and not r["reminders"]
        assert r["unchecked"] == ["机会点", "机会点", "机会点", "客户", "客户", "客户", "审批单"]          # 按对象顺序列出没验的指向
        by = {o["name"]: o for o in r["objects"]}
        assert by["机会点"]["status"] == "draft" and "指向未验证 3 条" in by["机会点"]["why"]
        assert by["产品"]["status"] == "dangling" and "不做指向检查" in by["产品"]["why"][0] and "还没跑" in by["产品"]["why"][0]   # 没有主表：不做指向检查，可以两两对照（弱验证）
        assert "产品" not in r["unchecked"] and by["产品"]["pointers"] == 2 and by["产品"]["weak"] == 0
        assert "弱验证也做不了" in by["区域"]["why"][0]                                              # 只有一组指向：连弱验证也做不了

    def test_verified_needs_every_pointer_checked_and_the_home_verified(self, built):
        r = om.check_model(built["model"], built["facts"], built["evidence"])
        assert r["status"] == "verified" and not r["unchecked"] and not r["gaps"] and not r["reminders"]
        by = {o["name"]: o for o in r["objects"]}
        assert by["机会点"]["status"] == "verified" and (by["机会点"]["verified"], by["机会点"]["by_threshold"], by["机会点"]["warned"]) == (3, 1, 0)   # 阈值内通过算通过，不是告警
        assert by["客户"]["status"] == "verified" and by["客户"]["verified"] == 3 and by["审批单"]["status"] == "verified"
        assert by["产品"]["status"] == "dangling" and (by["产品"]["weak"], by["产品"]["weak_warn"]) == (2, 0) and "弱验证" in by["产品"]["why"][0]
        assert by["区域"]["status"] == "dangling" and by["区域"]["weak"] == 0
        # 指向检查的结果作废（比如语句变了）：指进来的指向全成了未验证，对象回到草稿
        r = om.check_model(built["model"], built["facts"], None)
        assert r["status"] == "draft" and next(o for o in r["objects"] if o["name"] == "客户")["status"] == "draft"

    def test_a_pointer_that_did_not_match_is_a_gap_unless_explained(self, built):
        """默认主张下预测表的 3 行孤儿让那条指向不成立：标了 reliable: false 并写原因才算有了交代。"""
        script = oc.build_profile_script(om.build_network(built["static"], built["facts"], None), built["facts"], None)
        from _opp_sim import make_db
        con, entries = make_db(), []
        for s in script["statements"]:
            entries.append(oc.make_statement_result(s["id"], oc.parse_result_text(__import__("_opp_sim").to_json(
                __import__("_opp_sim").run_sql(con, s["sql"].replace("<数据日期>", "2026-12-18")))), s["fingerprint"]))
        ev = oc.judge(entries, script=script)
        r = om.check_model(built["model"], built["facts"], ev)
        assert r["status"] == "draft"
        assert any("DWB_OPP_FCST_M.opp_id → 机会点：数据没对上（663 个非空值里 3 个在主表里找不到）" in g["message"] for g in r["gaps"])
        model = copy.deepcopy(built["model"])
        p = next(p for p in _obj(model, "机会点")["pointers"] if p["asset"] == FCST)
        p.update(reliable=False, issue="遗留预测")
        r = om.check_model(model, built["facts"], ev)
        assert not r["gaps"] and r["status"] == "verified"                                   # 交代了：含告警，仍可出稿
        p.update(reliable=True, issue="")
        next(x for x in _obj(model, "机会点")["pointers"] if x["asset"] == FCST)["notes"] = []
        r2 = om.check_model(model, built["facts"], ev)
        assert any("没对上" in g["message"] for g in r2["gaps"])

    def test_relations_need_a_short_name(self, built):
        """对象之间的关系由工具按指向起草（骨架里就列好、名字留空），模型只起一个不超过 4 个字的名字；没起、太长、对不上指向的都只是提醒。"""
        sk = om.model_skeleton(built["facts"])
        assert sk["relations"] and all(r["name"] == "" and set(r) == {"from", "to", "name"} for r in sk["relations"])
        model = copy.deepcopy(built["model"])
        model["relations"] = [r for r in model["relations"] if r["to"] != "客户"] + [{"from": "机会点", "to": "产品", "name": "针对的产品类型"},
                                                                               {"from": "机会点", "to": "不存在", "name": "x"}]
        r = om.check_model(model, built["facts"], built["evidence"])
        msgs = [x["message"] for x in r["reminders"] if x["where"] == "relations"]
        assert any("还没起名" in m and "机会点 → 客户（角色：所属客户" in m and "审批单 → 客户" in m for m in msgs), msgs
        assert any("超过了 4 个字" in m for m in msgs) and any("两圈之间没有指向" in m for m in msgs)
        assert r["status"] == "verified" and not r["gaps"]                        # 只是提醒，不拦出稿

    def test_data_needs_a_cited_check_with_a_verdict(self, built):
        model = copy.deepcopy(built["model"])
        _obj(model, "客户")["confirmation"] = "data"
        reminders = [r["message"] for r in om.check_model(model, built["facts"], built["evidence"])["reminders"]]
        assert any("写了 data（数据验证过），但 evidence 里没有引用有结论的检查" in m for m in reminders)
        _obj(model, "客户")["evidence"].append("O999 不存在")
        assert any("引用的检查 O999 不存在" in r["message"] for r in om.check_model(model, built["facts"], built["evidence"])["reminders"])

    def test_reminders_that_do_not_block(self, built):
        model = copy.deepcopy(built["model"])
        _obj(model, "审批单")["members"].append({"asset": PLAN, "note": "挂错了"})      # 归进来、却没有一列直接指向主表
        _obj(model, "客户")["members"][0].pop("role", None)
        _obj(model, "客户经理")["pointers"] = [{"asset": CUST, "column": "manager_id", "role": "客户的客户经理"}]
        model["objects"].append({"name": "孤儿", "source": INFO, "key": {"column": "opp_id"}, "members": [{"asset": INFO, "role": "主表"}], "pointers": []})
        r = om.check_model(model, built["facts"], built["evidence"])
        messages = [x["message"] for x in r["reminders"]]
        assert any("表 DWB_OPP_PLAN_D 归在对象「审批单」里，但没有一列直接指向主表 DWB_OPP_APPROVAL_D" in m for m in messages)
        assert any("表 DIM_CUSTOMER 在对象「客户」里没写角色" in m for m in messages)
        assert any("对象「孤儿」既没有指向它的列、也没有别的成员表" in m for m in messages)
        assert any("有 1 个关系列还没归指向" in m and "DWB_OPP_INFO_D.manager_id" in m for m in messages)
        assert any("孤儿」的主表 DWB_OPP_INFO_D 没列在 members 里" in m for m in messages) is False      # 主表列了就不提醒

    def test_never_raises_on_junk(self, built):
        for junk in (None, [], "x", {"objects": "x", "actions": {}}, {"objects": [{"name": "a", "key": "x", "members": "x", "pointers": [{"asset": 1}]}],
                                 "actions": [{"name": 1, "acts_on": [], "recorded_in": "x"}], "issues": [1, {"affects": "x"}]}):
            r = om.check_model(junk, built["facts"], built["evidence"])
            assert r["status"] == "draft"
            om.render_html(om.materialize(junk, built["facts"], built["evidence"]), built["facts"])
            full = om.materialize(junk, built["facts"], built["evidence"])
            json.dumps(full, ensure_ascii=False)                                           # 推出来的东西都能落盘


class TestTheNetworkIsDerived:
    def test_edges_go_to_the_home_only_one_per_table_and_object(self, built):
        net = om.build_network(built["model"], built["facts"], built["evidence"])
        assert [(e["object"], e["from"], e["to"]) for e in net["edges"]] == [            # 按对象名、指向方排
            ("审批单", INFO, APPL), ("客户", APPL, CUST), ("客户", INFO, CUST), ("客户", PLAN, CUST),
            ("机会点", APPL, INFO), ("机会点", FCST, INFO), ("机会点", PLAN, INFO)]
        assert net["edges"][4]["keys"] == [p for p in net["by_object"]["机会点"] if p["asset"] == APPL]
        assert all(e["multiplicity"]["to"] == "1" for e in net["edges"])
        assert net["edges"][2]["multiplicity"]["from"] == "0..N" and net["edges"][6]["multiplicity"]["from"] == "0..N"   # 一张审批单可拆成多个机会点
        assert net["unassigned"] == [] and net["holders"]["客户"] == [INFO, PLAN, APPL]

    def test_direct_joins_dangling_objects_and_states(self, built):
        net = om.build_network(built["model"], built["facts"], built["evidence"])
        assert om.direct_joins(net)["机会点"] == [PLAN, FCST, APPL] and om.direct_joins(net)["产品"] == [INFO, APPL]
        states = {(p["object"], p["asset"]): p["verification"] for p in net["pointers"]}
        assert states[("机会点", FCST)] == "data_ok" and states[("机会点", PLAN)] == "data" and states[("客户", INFO)] == "data"   # 阈值内通过 ≠ 含告警
        assert states[("产品", INFO)] == "weak" and states[("客户经理", CUST)] == "weak"                # 没有主表：和别的指向两两对得上 = 弱验证
        assert states[("区域", CUST)] == "static"                                                       # 只有一组指向：没得对照
        lk = [(l["from"], l["to"], l["kind"], l["verification"]) for l in net["links"]]
        assert (FCST, INFO, "home", "data_ok") in lk and (PLAN, INFO, "home", "data") in lk and (APPL, "obj:产品", "virtual", "weak") in lk and (CUST, "obj:区域", "virtual", "static") in lk and len(lk) == 12
        assert {v["id"] for v in net["virtual"]} == {"obj:产品", "obj:客户经理", "obj:区域"} and next(v for v in net["virtual"] if v["object"] == "产品")["weak"] == 2
        assert not [e for e in net["edges"] if e["object"] in ("产品", "客户经理", "区域")]
        full = om.materialize(built["model"], built["facts"], built["evidence"], object_dir=str(built["root"]))
        node = next(n for n in full["nodes"] if n["asset"] == PLAN)
        assert node["object"] == "机会点" and node["role"] == "方案明细" and [p["object"] for p in node["pointers_out"]] == ["机会点", "客户"]
        assert node["direct"] == {"机会点": [FCST, APPL], "客户": [INFO, APPL]}                          # 指向同一个对象的其它表可以直接 join
        info = next(n for n in full["nodes"] if n["asset"] == INFO)
        assert info["home_of"] == ["机会点"] and [p["asset"] for p in info["pointers_in"]] == [PLAN, FCST, APPL]
        assert info["manual_html"] == f"{INFO}/asset_manual.html" and info["manual_status"] == "verified"
        cust = next(n for n in full["nodes"] if n["asset"] == CUST)
        assert cust["home_of"] == ["客户"] and cust["direct"]["客户经理"] == [INFO] and cust["direct"]["区域"] == []   # 线上只有它自己

    def test_multiplicity_hint_follows_the_pointing_tables_grain(self, built):
        net = om.build_network(built["model"], built["facts"], built["evidence"])
        by = {(e["object"], e["from"]): e["multiplicity"]["from"] for e in net["edges"]}
        assert by[("机会点", FCST)] == "0..N" and by[("审批单", INFO)] == "0..N"            # 指向列不在粒度键里 → 零到多行
        model = copy.deepcopy(built["model"])
        model["objects"].append({"name": "方案", "source": PLAN, "key": {"column": "plan_id"}, "members": [{"asset": PLAN}],
                                 "pointers": [{"asset": FCST, "column": "opp_id"}]})
        net = om.build_network(model, built["facts"], None)
        assert len(net["edges"]) == 8 and net["edges"][-1]["multiplicity"] == {"from": "0..N", "to": "1"}


class TestMaterializeAndRender:
    def test_the_models_own_notes_survive_and_the_tool_adds_its_own_fields(self, built):
        full = om.materialize(built["model"], built["facts"], built["evidence"])
        assert full["notes"] == built["model"]["notes"] and full["actions"][0]["name"] == "审批通过并转化"
        assert {"objects", "nodes", "edges", "links", "virtual_nodes", "direct_joins", "unassigned", "checks", "profile", "coverage", "status", "reminders", "generated_at"} <= set(full)
        assert full["coverage"] == {"assets": 5, "verified_manuals": 5, "objects": 6, "dangling": 3, "verified_objects": 3,
                                    "pointers": 12, "edges": 7, "unassigned": 0,
                                    "pointer_states": {"data": 6, "data_ok": 1, "data_warn": 0, "refuted": 0, "unchecked": 0, "weak": 4, "weak_warn": 0, "static": 1},
                                    "by_threshold": 1, "relations": 9, "unnamed_relations": 0}
        assert [c["id"] for c in full["checks"]] == [f"O{i:03d}" for i in range(1, 13)] and full["checks"][0]["kind"] == "指向检查" and full["checks"][3]["kind"] == "弱验证"
        assert len(full["links"]) == 12 and len(full["virtual_nodes"]) == 3
        rel = {(r["from"], r["to"]): r["name"] for r in full["relations"]}                 # 对象之间的关系 + 名字（≤ 4 字）：全网图边上写它
        assert rel == {("审批单", "机会点"): "转化", ("机会点", "审批单"): "来源", ("机会点", "客户"): "归属", ("审批单", "客户"): "申请", ("机会点", "产品"): "针对",
                       ("审批单", "产品"): "针对", ("机会点", "客户经理"): "负责", ("客户", "客户经理"): "维护", ("客户", "区域"): "位于"}
        assert all(len(r["name"]) <= om.RELATION_NAME_MAX and r["count"] >= 1 and r["roles"] for r in full["relations"])
        obj = next(o for o in full["objects"] if o["name"] == "机会点")
        assert obj["status"] == "verified" and obj["holders"] == [PLAN, FCST, APPL] and obj["actions"] == ["审批通过并转化", "直接创建", "阶段推进", "赢单 / 输单", "客户转派"]
        assert obj["pointers"][1]["stats"]["orphan_cnt"] == 3 and "member_of" not in obj["pointers"][0]

    def test_json_and_html_come_from_the_same_content(self, built):
        root = str(built["root"])
        full = om.materialize(built["model"], built["facts"], built["evidence"], object_dir=root)
        html = om.render_html(full, built["facts"])
        payload = json.loads(re.search(r'<script type="application/json" id="payload">(.*?)</script>', html, re.S).group(1))
        assert payload["model"]["status"] == "verified" and payload["model"]["objects"] == full["objects"] and payload["model"]["edges"] == full["edges"]
        assert set(payload["assets"]) == {INFO, PLAN, FCST, APPL, CUST}                          # 各表的族与列塞进页面供下钻
        assert "__PAYLOAD__" not in html and "const DATA = JSON.parse" in html
        assert "指向同一个对象的任意两组键可以直接相等 join" in html and "可直接连接" in html    # 人看得出谁能直连谁
        assert not list(Path(root).glob("*.md"))                                                   # 交付物只有 json + html

    def test_the_static_model_is_a_draft_and_still_renders(self, built):
        full = om.materialize(built["static"], built["facts"], None, object_dir=str(built["root"]))
        assert full["status"] == "draft" and full["coverage"]["pointer_states"] == {"data": 0, "data_ok": 0, "data_warn": 0, "refuted": 0, "unchecked": 7, "weak": 0, "weak_warn": 0, "static": 5}
        assert sum(1 for o in full["objects"] if o["status"] == "draft") == 3
        html = om.render_html(full, built["facts"])
        assert "草稿" in html and "__PAYLOAD__" not in html

    def test_golden_files(self, built):
        assert ov.render_facts(built["facts"]) == (EXPECTED / "facts.txt").read_text(encoding="utf-8")
        assert oc.render_verification_report(built["evidence"], "网") == (EXPECTED / "verification_report.txt").read_text(encoding="utf-8")
        assert re.sub(r"生成时间：\d{4}-\d\d-\d\d \d\d:\d\d:\d\d", "生成时间：<T>", oc.render_script_sql(built["script"])) == \
            (EXPECTED / "profile.sql").read_text(encoding="utf-8")
