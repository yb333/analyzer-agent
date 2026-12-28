"""对象语义模型的结构、提醒、渲染（object_model，对象本体技能 dws-object-ontology）测试。

模型由模型从头写；工具只守两条底线、其余只提醒。这里锁住：
    结构同源        说明文档、空骨架、形状检查都从 SPEC 生成；骨架把输入的表先列进 sources
    每张表都有角色   输入的每张表都要在 sources 里；名字引用要能落地（表、列、族、关系的对端、动作名），名字不能重；
                    对象标识列要在主数据源的粒度键里——做不到是缺口
    查没查数据如实   写了 data 要引用有结论的检查；状态升到「已验证」要求主数据源的说明书已验证、
                    且两端都有数据的每条关系都引用了有结论的检查
    工具算的部分     关系的验证状态按引用的检查算；数据映射补挂接事实与映射关系；模型写的 notes 不被盖掉
    渲染            Markdown / json / html 同源；参考模型的静态版与数据验证版与黄金一致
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


def _norm(text: str) -> str:
    return re.sub(r"生成时间[： ]\d{4}-\d\d-\d\d \d\d:\d\d(:\d\d)?", "生成时间 <T>", text)


@pytest.fixture(scope="module")
def built(opp_built):
    return opp_built


class TestSpecIsTheSingleSource:
    def test_doc_and_skeleton_come_from_one_definition(self, built):
        facts = built["facts"]
        doc, sk = om.model_schema_doc(), om.model_skeleton(facts)
        for path, *_ in om.SPEC:
            assert f"`{path}`" in doc, path
        leaves = [p for p, k, *_ in om.SPEC if k not in ("obj", "obj[]")]
        assert leaves == ["schema_version", "object.name", "object.definition", "object.source", "object.grain",
                          "object.key.name", "object.key.column", "object.time_basis", "object.count", "object.evidence",
                          "object.confirmation", "notes"]
        assert sk["schema_version"] == om.MODEL_SCHEMA_VERSION and sk["object"]["key"] == {"name": "", "column": ""}
        assert sk["object"]["count"] is None and sk["relations"] == [] and sk["notes"] == []

    def test_skeleton_lists_every_input_table_but_guesses_nothing_else(self, built):
        sk = om.model_skeleton(built["facts"])
        assert [s["asset"] for s in sk["sources"]] == ["DIM_CUSTOMER", "DWB_OPP_APPROVAL_D", "DWB_OPP_FCST_M",
                                                        "DWB_OPP_INFO_D", "DWB_OPP_PLAN_D"]   # 从对象目录下认出来的顺序
        assert all(s["role"] == "" for s in sk["sources"]) and sk["object"]["name"] == ""
        assert doc_mentions(om.model_schema_doc(), "不存取数路径", "每张表都有角色", "查没查数据要如实", "kind` 自己起名，不设枚举")

    def test_schema_doc_is_the_golden(self):
        assert om.model_schema_doc() == (EXPECTED / "schema.md").read_text(encoding="utf-8")


def doc_mentions(doc: str, *needles: str) -> bool:
    return all(n in doc for n in needles)


class TestEveryTableHasARole:
    def test_reference_model_covers_every_table(self, built):
        r = om.check_model(built["model"], built["facts"], built["evidence"])
        assert r["gaps"] == [] and r["status"] == "verified"

    def test_a_table_without_a_role_is_a_gap(self, built):
        m = copy.deepcopy(built["model"])
        m["sources"] = [s for s in m["sources"] if s["asset"] != "DIM_CUSTOMER"]
        r = om.check_model(m, built["facts"], built["evidence"])
        assert r["status"] == "draft" and [g["where"] for g in r["gaps"]] == ["sources"]
        assert "DIM_CUSTOMER" in r["gaps"][0]["message"] and "没有角色" in r["gaps"][0]["message"]

    @pytest.mark.parametrize("where,edit,needle", [
        ("asset", lambda m: m["properties"][0]["items"][0]["source"].__setitem__("asset", "NOPE"), "没登记的表 'NOPE'"),
        ("column", lambda m: m["relations"][0]["keys"][0]["from"].__setitem__("column", "nope"), "没有列 'nope'"),
        ("family", lambda m: m["properties"][0]["items"][0]["source"].__setitem__("family", "P99"), "没有族 'P99'"),
        ("to", lambda m: m["relations"][0].__setitem__("to", "DWB_OPP_PLAN_D"), "是一张表的名字——写组成部分的名字"),
        ("to empty", lambda m: m["relations"][0].__setitem__("to", ""), "没写 to"),
        ("from", lambda m: m["relations"][0].__setitem__("from", "客户"), "from 必须是对象本身"),
        ("action ref", lambda m: m["relations"][0].__setitem__("produced_by", "没有的动作"), "引用的动作 '没有的动作' 不存在"),
        ("affects", lambda m: m["issues"][0].__setitem__("affects", ["没有的关系"]), "不是关系名也不是动作名"),
        ("acts_on", lambda m: m["actions"][0].__setitem__("acts_on", "没这个"), "「没这个」不是对象、组成部分"),
        ("recorded_in", lambda m: m["actions"][0]["recorded_in"][0].__setitem__("columns", ["nope"]), "没有列 'nope'"),
        ("identity_in", lambda m: m["object"]["identity_in"][1].__setitem__("columns", ["nope"]), "没有列 'nope'"),
    ])
    def test_a_name_that_does_not_resolve_is_a_gap(self, built, where, edit, needle):
        m = copy.deepcopy(built["model"])
        edit(m)
        r = om.check_model(m, built["facts"], built["evidence"])
        assert r["status"] == "draft" and any(needle in g["message"] for g in r["gaps"]), (where, r["gaps"])

    @pytest.mark.parametrize("label", ["relations", "actions", "parts"])
    def test_names_are_keys_so_they_cannot_repeat(self, built, label):
        m = copy.deepcopy(built["model"])
        m[label].append(copy.deepcopy(m[label][0]))
        r = om.check_model(m, built["facts"], built["evidence"])
        assert any(g["where"] == {"relations": "关系", "actions": "动作", "parts": "组成部分"}[label] and "重复" in g["message"]
                   for g in r["gaps"])

    def test_object_key_must_be_a_column_in_the_main_sources_grain(self, built):
        m = copy.deepcopy(built["model"])
        m["object"]["key"]["column"] = "cust_id"                     # 在主数据源里，但一个客户不止一行
        r = om.check_model(m, built["facts"], built["evidence"])
        assert r["key"] == {"column": "cust_id", "in_grain": False, "source_status": "verified"} and r["status"] == "draft"
        assert "不在主数据源 DWB_OPP_INFO_D 的粒度键里" in r["gaps"][0]["message"]
        m["object"]["key"]["column"] = "nope"
        assert "没有列 'nope'" in om.check_model(m, built["facts"])["gaps"][0]["message"]
        assert om.check_model(built["model"], built["facts"], built["evidence"])["key"] == {
            "column": "opp_id", "in_grain": True, "source_status": "verified"}


class TestWhereATableSits:
    """一张表挂在哪个逻辑节点下面：模型在 sources 里写了 node 的按模型，没写按模型里的引用算；哪儿都没挂的归对象节点——
    图上每张输入的表都看得见。一个节点下有多张表时，表要写清自己在节点里是什么、靠哪几列挂；粒度键相同的表提醒疑似重复。"""

    def test_node_is_derived_from_references_unless_the_model_says_otherwise(self, built):
        where = om.asset_nodes(built["model"])
        assert (where["DWB_OPP_PLAN_D"]["node"], where["DWB_OPP_PLAN_D"]["node_role"]) == ("方案", "主表")
        assert (where["DIM_CUSTOMER"]["node"], where["DWB_OPP_APPROVAL_D"]["node"]) == ("客户", "审批单")   # 关联键的对端
        assert (where["DWB_OPP_INFO_D"]["node"], where["DWB_OPP_INFO_D"]["node_role"]) == ("机会点", "")  # 主数据源就是对象自己
        assert all("node_given" not in v or v["node_given"] == "" for v in where.values())

    def test_a_second_table_under_a_node_and_a_suspected_duplicate(self, built):
        facts, model = copy.deepcopy(built["facts"]), copy.deepcopy(built["model"])
        twin = copy.deepcopy(next(a for a in facts["assets"] if a["name"] == "DWB_OPP_PLAN_D"))
        twin["name"], twin["rows"] = "DWB_OPP_PLAN_NODE_D", 180
        next(a for a in facts["assets"] if a["name"] == "DWB_OPP_PLAN_D")["rows"] = 180
        facts["assets"].append(twin)
        facts["same_grain"] = ov.same_grain(facts["assets"])
        model["sources"].append({"asset": "DWB_OPP_PLAN_NODE_D", "role": "组成部分的数据源", "node": "方案", "node_role": "明细"})
        msgs = [r["message"] for r in om.check_model(model, facts, built["evidence"])["reminders"]]
        assert any("没写靠哪几列挂在它的主表上" in m for m in msgs), msgs              # 写了节点内角色，就要说清怎么挂
        assert any("疑似重复" in m and "180" in m for m in msgs), msgs                   # 粒度键相同、行数相同
        model["sources"][-1].update(attach_key=["plan_id"])
        assert not any("attach_key" in r["where"] for r in om.check_model(model, facts, built["evidence"])["reminders"])
        full = om.materialize(model, facts, built["evidence"])
        by = {s["asset"]: s for s in full["sources"]}
        node = by["DWB_OPP_PLAN_NODE_D"]
        assert (node["node"], node["node_role"], node["attach_key"], node["same_as"]) == ("方案", "明细", ["plan_id"], ["DWB_OPP_PLAN_D"])
        assert by["DWB_OPP_PLAN_D"]["same_as"] == ["DWB_OPP_PLAN_NODE_D"]
        assert "节点「方案」的明细，按 `plan_id` 挂" in om.render_model(model, facts, built["evidence"])   # markdown 的数据映射里也看得见
        model["sources"][-1]["node"] = "方案明细"                                             # 落不了地的节点：提醒，按引用算
        res = om.check_model(model, facts, built["evidence"])
        assert any("不是模型里的节点" in r["message"] for r in res["reminders"])
        assert {s["asset"]: s["node"] for s in om.enrich_sources(model, facts)}["DWB_OPP_PLAN_NODE_D"] == "机会点"


class TestUpstreamGate:
    def test_a_draft_manual_upstream_is_a_reminder_and_shows_at_prepare(self, built):
        """对象级对上游有门槛：说明书写得再好，站着的表没验证就要提醒（只提醒不拦；主数据源没验证时状态本来就到不了已验证）。"""
        facts = copy.deepcopy(built["facts"])
        next(a for a in facts["assets"] if a["name"] == "DIM_CUSTOMER")["status"] = "draft"
        res = om.check_model(built["model"], facts, built["evidence"])
        assert res["status"] == "verified" and res["gaps"] == []                 # 关联对象的说明书没验证：只提醒，不影响状态
        assert any("DIM_CUSTOMER 的资产说明书还没验证（draft）" in r["message"] for r in res["reminders"])
        next(a for a in facts["assets"] if a["name"] == "DWB_OPP_INFO_D")["status"] = "draft"
        res = om.check_model(built["model"], facts, built["evidence"])
        assert res["status"] == "draft"                                           # 主数据源的说明书没验证：状态到不了已验证
        assert any("DWB_OPP_INFO_D 的资产说明书还没验证" in r["message"] for r in res["reminders"])
        assert not [r for r in om.check_model(built["model"], built["facts"], built["evidence"])["reminders"] if "资产说明书还没验证" in r["message"]]


class TestDataHonesty:
    def test_static_model_is_a_draft_with_four_unverified_relations(self, built):
        r = om.check_model(built["static"], built["facts"], None)
        assert r["status"] == "draft" and r["gaps"] == []
        assert r["unchecked"] == ["包含方案", "包含预测", "来源于审批单", "属于客户"]
        assert len(r["reminders"]) == 4 and all("还没用数据验证" in x["message"] for x in r["reminders"])
        assert built["static"]["relations"][0]["multiplicity"] == {"from": "1", "to": "1..N"}      # 想当然：至少一个

    def test_verified_needs_the_main_source_verified_and_every_two_sided_relation_checked(self, built):
        facts, ev = built["facts"], built["evidence"]
        assert om.check_model(built["model"], facts, ev)["status"] == "verified"
        assert om.check_model(built["model"], facts, None)["status"] == "draft"          # 没查数据
        f2 = copy.deepcopy(facts)
        next(a for a in f2["assets"] if a["name"] == "DWB_OPP_INFO_D")["status"] = "draft"
        r = om.check_model(built["model"], f2, ev)
        assert r["status"] == "draft" and r["gaps"] == [] and any("没到已验证" in x["message"] for x in r["reminders"])
        m = copy.deepcopy(built["model"])
        m["relations"][1]["evidence"] = [e for e in m["relations"][1]["evidence"] if not e.startswith("O")]
        assert om.check_model(m, facts, ev)["unchecked"] == ["包含预测"]                      # 去掉引用的检查就又没验证了

    def test_data_needs_a_cited_check_with_a_verdict(self, built):
        m = copy.deepcopy(built["model"])
        m["actions"][1]["confirmation"] = "data"
        m["actions"][1]["evidence"] = ["说明书里说 apply_no 为空表示不是审批转来的"]
        r = om.check_model(m, built["facts"], built["evidence"])
        assert any(x["where"] == "actions[1]" and "写了 data" in x["message"] for x in r["reminders"]) and r["gaps"] == []
        m = copy.deepcopy(built["model"])
        m["object"]["evidence"] = m["object"]["evidence"] + ["O999 不存在的检查"]
        assert any("O999 不存在" in x["message"] for x in om.check_model(m, built["facts"], built["evidence"])["reminders"])
        assert any("没写角色" in x["message"] for x in om.check_model(om.model_skeleton(built["facts"]), built["facts"])["reminders"])

    def test_data_showing_a_claim_false_is_still_evidence(self, built):
        """被数据否证的检查也算验证过：包含预测引用的 O003 不成立，但关系仍是「验证过（含告警）」。"""
        full = om.materialize(built["model"], built["facts"], built["evidence"])
        rel = {r["name"]: r for r in full["relations"]}
        assert {k: v["verification"] for k, v in rel.items()} == {
            "包含方案": "data_warn", "包含预测": "data_warn", "来源于审批单": "data_warn", "属于客户": "data_warn",
            "针对产品": "static", "由客户经理负责": "static"}
        assert rel["包含预测"]["cited"][:2] == ["O004", "O003"] and rel["包含方案"]["multiplicity"] == {"from": "1", "to": "0..N"}

    def test_never_raises_on_junk(self, built):
        for junk in (None, [], "x", {"object": "nope", "relations": [{"keys": "x"}], "sources": [{"asset": 1}]}):
            r = om.check_model(junk, built["facts"], built["evidence"])
            assert r["status"] == "draft" and r["gaps"]
            assert om.render_model(junk, built["facts"], built["evidence"]).startswith("# 对象语义模型")
            assert om.format_notes(r)


class TestMaterializeAndRender:
    def test_sources_are_enriched_and_feeds_are_computed(self, built):
        full = om.materialize(built["model"], built["facts"], built["evidence"], object_dir=str(built["root"]))
        by = {s["asset"]: s for s in full["sources"]}
        assert set(by) == {"DIM_CUSTOMER", "DWB_OPP_APPROVAL_D", "DWB_OPP_FCST_M", "DWB_OPP_INFO_D", "DWB_OPP_PLAN_D"}
        assert (by["DWB_OPP_INFO_D"]["anchor"], by["DWB_OPP_INFO_D"]["anchor_unique"]) == (["opp_id"], True)
        assert (by["DWB_OPP_PLAN_D"]["anchor"], by["DWB_OPP_PLAN_D"]["anchor_unique"], by["DWB_OPP_PLAN_D"]["grain_columns"]) == (
            ["opp_id"], False, "plan_id, data_date")
        assert by["DIM_CUSTOMER"]["anchor"] == [] and by["DIM_CUSTOMER"]["grain"] == "每个客户一行"
        assert by["DWB_OPP_APPROVAL_D"]["manual_html"] == "DWB_OPP_APPROVAL_D/asset_manual.html"   # 资产目录就在对象目录下
        assert by["DWB_OPP_INFO_D"]["time_basis"] == "按日快照" and by["DWB_OPP_INFO_D"]["feeds"]["object"] == ["定义", "状态", "分类"]
        assert by["DWB_OPP_PLAN_D"]["feeds"] == {"object": [], "properties": 0, "parts": ["方案"],
                                                "relations": ["包含方案", "属于客户"], "actions": ["方案创建 / 提交 / 确认"]}
        assert by["DIM_CUSTOMER"]["feeds"]["relations"] == ["属于客户"] and by["DWB_OPP_INFO_D"]["feeds"]["properties"] == 6

    def test_the_models_own_notes_survive_and_the_tool_adds_its_own_fields(self, built):
        full = om.materialize(built["model"], built["facts"], built["evidence"])
        assert isinstance(full["notes"], list) and "不保存取数路径" in full["notes"][0]
        assert full["reminders"] == {"gaps": [], "reminders": []} and full["status"] == "verified"
        assert [c["id"] for c in full["checks"]] == [f"O{i:03d}" for i in range(1, 12)]
        assert full["checks"][2] == {"id": "O003", "kind": "引用完整性", "assets": ["DWB_OPP_FCST_M", "DWB_OPP_INFO_D"],
                                     "purpose": "预测.机会点编号 → 机会点.机会点编号：孤立记录数", "claim": "orphan_cnt = 0",
                                     "holds": False, "sql": full["checks"][2]["sql"], "scope": "", "result": "orphan_cnt=3"}
        assert len(full["profile"]["rows"]) == len(oc.build_profile_script(built["facts"])["statements"]) == 24
        assert full["key"] == {"column": "opp_id", "in_grain": True, "source_status": "verified"}

    def test_markdown_json_html_come_from_the_same_content(self, built):
        facts, ev, root = built["facts"], built["evidence"], str(built["root"])
        md = om.render_model(built["model"], facts, ev, object_dir=root)
        full = om.materialize(built["model"], facts, ev, object_dir=root)
        for must in ("# 对象语义模型：机会点", "**已验证**", "## 定义", "### 在各张表里的标识", "### 状态：阶段", "## 属性", "## 组成部分",
                     "## 关系", "### 组合｜包含预测", "机会点 **0..1** ── **0..N** 预测", "**验证通过（含告警）**（O004、O003、O009、O011）",
                     "## 动作", "### 客户转派（作用于 机会点）", "## 数据映射", "## 一致性问题", "**引用悬空**：预测表有 3 行",
                     "## 依据与数据检查", "检查 11 笔：成立 6｜不成立 4", "- O008 冗余一致性", "→ 不成立", "## 说明"):
            assert must in md, must
        static = om.render_model(built["static"], facts, None, object_dir=root)
        assert "**草稿**（关系未验证 4 条）" in static and "客户转派" not in static and "**未做数据验证**" in static
        html = om.render_html(full, facts)
        assert "__PAYLOAD__" not in html and "<script src=" not in html
        payload = json.loads(re.search(r'<script type="application/json" id="payload">(.*?)</script>', html, re.S).group(1))
        assert payload["model"] == full and set(payload["assets"]) == {a["name"] for a in facts["assets"]}
        fam = next(f for f in payload["assets"]["DWB_OPP_PLAN_D"]["families"] if f["name"] == "引用副本")
        assert [c["name"] for c in fam["columns"]] == ["opp_name", "cust_id"] and fam["columns"][0]["origin"][0]["table"] == "ods.ods_opp_info"

    def test_golden_files(self, built):
        root = str(built["root"])
        assert ov.render_facts(built["facts"]) == (EXPECTED / "facts.md").read_text(encoding="utf-8")
        assert _norm(om.render_model(built["static"], built["facts"], None, object_dir=root)) == \
            (EXPECTED / "object_model.static.md").read_text(encoding="utf-8")
        assert _norm(om.render_model(built["model"], built["facts"], built["evidence"], object_dir=root)) == \
            (EXPECTED / "object_model.verified.md").read_text(encoding="utf-8")
        assert oc.render_verification_report(built["evidence"], "机会点") == (EXPECTED / "verification_report.md").read_text(encoding="utf-8")

    def test_expected_dir_contents(self):
        assert sorted(p.name for p in EXPECTED.iterdir()) == [
            "facts.md", "object_model.static.md", "object_model.verified.md", "profile.sql", "schema.md", "verification_report.md"]
