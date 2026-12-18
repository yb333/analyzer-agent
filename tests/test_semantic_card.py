"""本体卡（semantic_card）测试：模板、六条形式校验、状态、渲染。

参考卡（_reference_card：我充当模型手填的卡）必须 0 错误；渲染结果与
expected/ 下的黄金快照逐行一致。逐条不变量各自有正反用例。

运行:
    pytest tests/test_semantic_card.py -v
"""

import copy
import re
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANALYZER_REF = PROJECT_ROOT / "dws-pipeline-analyzer" / "references"
SEM_FIX = PROJECT_ROOT / "tests" / "fixtures" / "semantic"
sys.path.insert(0, str(ANALYZER_REF))
sys.path.insert(0, str(SEM_FIX))

import semantic_card as sc  # noqa: E402
import semantic_verify as sv  # noqa: E402
from _golden import build_pack  # noqa: E402
from _reference_card import reference_card  # noqa: E402
from _sqlite_sim import make_db, run_script  # noqa: E402

EXPECTED = SEM_FIX / "expected"


@pytest.fixture
def pack():
    return build_pack()


@pytest.fixture
def verified():
    p = build_pack()
    con = make_db()
    sv.merge_results(p, run_script(con, sv.build_profile_script(p, dialect="sqlite")))
    sv.merge_results(p, run_script(con, sv.build_targeted_script(p, dialect="sqlite")))
    return p


def _fid(pack, name):
    return next(f["id"] for f in pack["fields"] if f["name"] == name)


def _rules(card, pack):
    return sorted({e["rule"] for e in sc.validate_card(card, pack)})


def _of_rule(card, pack, rule):
    return [e for e in sc.validate_card(card, pack) if e["rule"] == rule]


def _norm(md_path: Path) -> str:
    return re.sub(r"生成时间 \d{4}-\d\d-\d\d \d\d:\d\d", "生成时间 <T>", md_path.read_text(encoding="utf-8"))


class TestTemplate:
    def test_template_only_lacks_business_names(self, pack):
        tpl = sc.card_template(pack)
        assert _rules(tpl, pack) == ["形状"]          # 只差一句话和业务名
        errs = sc.validate_card(tpl, pack)
        assert {e["where"] for e in errs} >= {"one_sentence", "objects[0].name"}
        assert all("属性名" in e["message"] for e in errs if e["where"].startswith("properties"))

    def test_template_covers_every_field(self, pack):
        tpl = sc.card_template(pack)
        assert _of_rule(tpl, pack, "守恒") == []

    def test_template_prefill(self, pack):
        tpl = sc.card_template(pack)
        fams = [p for p in tpl["properties"] if p.get("family")]
        assert len(fams) == 8
        roles = {p["family"]: p["role"] for p in fams}
        assert roles["G02"] == "measure" and roles["G05"] == "flag" and roles["G07"] == "attribute"
        assert all(p["confirmation"] == "static" for p in fams)      # 三个依据都坐实
        assert tpl["row_type"]["kind"] == "observation"
        assert [next(f["name"] for f in pack["fields"] if f["id"] == i) for i in tpl["row_type"]["grain_fields"]] \
            == ["cust_id", "data_date"]
        assert tpl["row_type"]["confirmation"] == "static"
        assert [x["kind"] for x in tpl["constraints"]] == ["unique", "unique", "not_null"]
        assert [r["fields"] for r in tpl["relations"]] == [["F001"], ["F002"]]
        assert tpl["asset"] == "DWB_CUST_ASSET_D" and tpl["enums"] == [] and tpl["pending"] == []


class TestReferenceCard:
    def test_static_card_passes_as_draft(self, pack):
        card = reference_card(pack)
        assert sc.validate_card(card, pack) == []
        st = sc.card_status(card, pack)
        assert st["status"] == "draft" and st["valid"] and st["mandatory"]["verified"] is False

    def test_data_card_passes_as_verified(self, verified):
        card = reference_card(verified, with_data=True)
        assert sc.validate_card(card, verified) == []
        assert sc.card_status(card, verified)["status"] == "verified"

    def test_data_card_without_data_is_rejected(self, pack):
        card = reference_card(pack, with_data=True)
        errs = sc.validate_card(card, pack)
        assert _rules(card, pack) == ["名实", "等级不可升"]       # 枚举取值也没了数据依据
        assert {e["where"] for e in errs} >= {"row_type", "objects[0]", "relations[0]"}
        assert sc.card_status(card, pack, errors=[])["status"] == "draft"   # 必验未齐也升不了


class TestConservation:
    def test_missing_field(self, pack):
        card = reference_card(pack)
        card["properties"] = [p for p in card["properties"] if p.get("family") != "G04"]
        errs = _of_rule(card, pack, "守恒")
        assert len(errs) == 24 and all("没有归属" in e["message"] for e in errs)

    def test_duplicate_property(self, pack):
        card = reference_card(pack)
        dup = next(p for p in card["properties"] if p.get("fields") == [_fid(pack, "cust_lvl")])
        card["properties"].append(copy.deepcopy(dup))
        errs = _of_rule(card, pack, "守恒")
        assert len(errs) == 1 and "重复归属" in errs[0]["message"]

    def test_skeleton_field_not_relisted(self, pack):
        card = reference_card(pack)
        card["properties"].append({"fields": [_fid(pack, "data_date")], "role": "time",
                                   "name": "数据日期", "definition": "", "confirmation": "static"})
        card["properties"].append({"fields": [_fid(pack, "etl_time")], "role": "technical",
                                   "name": "加工时间", "definition": "", "confirmation": "static"})
        errs = _of_rule(card, pack, "守恒")
        assert len(errs) == 2 and all("已在骨架里" in e["message"] for e in errs)

    def test_family_exclude_frees_a_member(self, pack):
        card = reference_card(pack)
        fam = next(p for p in card["properties"] if p.get("family") == "G08")
        member = _fid(pack, "region_lvl")
        fam["exclude"] = [member]
        card["properties"].append({"fields": [member], "role": "category", "name": "区域层级",
                                   "definition": "", "confirmation": "static"})
        assert _of_rule(card, pack, "守恒") == []

    def test_property_needs_family_or_fields(self, pack):
        card = reference_card(pack)
        card["properties"].append({"role": "measure", "name": "孤儿", "confirmation": "static"})
        assert any("family 与 fields 必须且只能填一个" in e["message"] for e in sc.validate_card(card, pack))
        card["properties"][-1]["fields"] = []
        assert any("字段清单不能为空" in e["message"] for e in sc.validate_card(card, pack))


class TestReferences:
    def test_unknown_ids(self, pack):
        card = reference_card(pack)
        n = len(card["properties"])
        card["properties"].append({"fields": ["F999"], "role": "measure", "name": "幽灵",
                                   "confirmation": "static"})
        card["properties"].append({"family": "G99", "role": "measure", "name": "幽灵族",
                                   "confirmation": "static"})
        errs = _of_rule(card, pack, "引用完整")
        assert len(errs) == 2
        assert {e["where"] for e in errs} == {f"properties[{n}].fields", f"properties[{n + 1}].family"}

    def test_wrong_asset_name(self, pack):
        card = reference_card(pack)
        card["asset"] = "OTHER"
        assert _rules(card, pack) == ["引用完整"]


class TestNoUpgrade:
    def test_row_type_data_without_evidence(self, pack):
        card = reference_card(pack)
        card["row_type"]["confirmation"] = "data"
        errs = _of_rule(card, pack, "等级不可升")
        assert len(errs) == 1 and errs[0]["where"] == "row_type"

    def test_row_type_data_with_evidence(self, verified):
        card = reference_card(verified, with_data=True)
        card["row_type"]["confirmation"] = "data"
        assert _of_rule(card, verified, "等级不可升") == []

    def test_human_is_not_open_to_model(self, pack):
        card = reference_card(pack)
        card["objects"][0]["confirmation"] = "human"
        errs = sc.validate_card(card, pack)
        assert any("定案由人" in e["message"] for e in errs)

    def test_property_cannot_be_data(self, pack):
        card = reference_card(pack)
        next(p for p in card["properties"] if p.get("family") == "G02")["confirmation"] = "data"
        errs = _of_rule(card, pack, "等级不可升")
        assert len(errs) == 1 and "proposal / static" in errs[0]["message"]

    def test_object_identity_in_observation_table(self, verified):
        """快照表里客户每天重复：整表不唯一，但「身份 + 时间」是唯一键 → 数据坐实成立。"""
        card = reference_card(verified, with_data=True)
        assert _of_rule(card, verified, "等级不可升") == []
        card["row_type"]["kind"] = "object"                       # 不再是观测：身份必须整表唯一
        errs = _of_rule(card, verified, "等级不可升")
        assert [e["where"] for e in errs] == ["objects[0]"]

    def test_relation_needs_targeted_results(self, pack, verified):
        card = reference_card(verified, with_data=True)
        rel = card["relations"][0]
        rel["confirmation"] = "data"
        assert _of_rule(card, verified, "等级不可升") == []
        assert _of_rule(card, pack, "等级不可升")                 # 没做专项验证 → 退回

    def test_unique_constraint_needs_grain_result(self, pack, verified):
        card = reference_card(pack)
        for c in card["constraints"]:
            c["confirmation"] = "data"
        errs = _of_rule(card, pack, "等级不可升")
        assert len(errs) == 3
        card2 = reference_card(verified, with_data=True)
        for c in card2["constraints"]:
            c["confirmation"] = "data"
        assert _of_rule(card2, verified, "等级不可升") == []

    def test_not_null_constraint_refuted_by_nulls(self, verified):
        """声明「联系电话非空」并写数据坐实：数据里有一成空值 → 退回。"""
        card = reference_card(verified, with_data=True)
        card["constraints"].append({"kind": "not_null", "text": "联系电话非空",
                                    "fields": [_fid(verified, "contact_phone")],
                                    "evidence": [], "confirmation": "data"})
        errs = _of_rule(card, verified, "等级不可升")
        assert len(errs) == 1 and "空值率不是 0" in errs[0]["message"]
        card["constraints"][-1]["confirmation"] = "static"
        assert _of_rule(card, verified, "等级不可升") == []


class TestEnums:
    def test_value_must_have_basis(self, pack):
        card = reference_card(pack)
        card["enums"][0]["values"].append({"value": "政府", "label": "政府"})
        errs = _of_rule(card, pack, "名实")
        assert len(errs) == 1 and "政府" in errs[0]["message"] and errs[0]["where"] == "enums[0]"

    def test_declared_and_actual_values(self, verified):
        card = reference_card(verified, with_data=True)        # 含 cust_lvl 的实际取值 A/B/C/D
        assert _of_rule(card, verified, "名实") == []
        card["enums"].append({"field": _fid(verified, "cust_lvl"), "name": "客户等级",
                              "values": [{"value": "E", "label": "E"}], "source": "data",
                              "confirmation": "static"})
        assert len(_of_rule(card, verified, "名实")) == 1

    def test_empty_values_and_bad_source(self, pack):
        card = reference_card(pack)
        card["enums"][0]["values"] = []
        card["enums"][0]["source"] = "guess"
        errs = sc.validate_card(card, pack)
        assert any(e["where"] == "enums[0].values" for e in errs)
        assert any(e["where"] == "enums[0].source" for e in errs)

    @pytest.mark.parametrize("path,value,where", [
        (("properties", 0, "role"), "metric", "properties[0].role"),
        (("row_type", "kind"), "snapshot", "row_type.kind"),
        (("objects", 0, "relation"), "owns", "objects[0].relation"),
        (("relations", 0, "cardinality"), "1:N", "relations[0].cardinality"),
        (("relations", 0, "mandatory"), "yes", "relations[0].mandatory"),
        (("constraints", 0, "kind"), "primary", "constraints[0].kind"),
    ])
    def test_enumerations(self, pack, path, value, where):
        card = reference_card(pack)
        node = card
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] = value
        errs = _of_rule(card, pack, "枚举合法")
        assert [e["where"] for e in errs] == [where]

    def test_pending_kind(self, pack):
        card = reference_card(pack)
        card["pending"].append({"kind": "note", "text": "随便记一笔"})
        assert [e["where"] for e in _of_rule(card, pack, "枚举合法")] == ["pending[1].kind"]
        card["pending"].append({"kind": "question", "text": ""})
        assert [e["where"] for e in _of_rule(card, pack, "形状")] == ["pending[2].text"]


class TestRender:
    def test_static_manual_matches_golden(self, pack):
        card = reference_card(pack)
        md = re.sub(r"生成时间 \d{4}-\d\d-\d\d \d\d:\d\d", "生成时间 <T>", sc.render_manual(card, pack))
        assert md == _norm(EXPECTED / "asset_manual.static.md")
        assert "> 状态：**草稿**" in md and "尚未执行剖析脚本" in md

    def test_verified_manual_matches_golden(self, verified):
        card = reference_card(verified, with_data=True)
        md = re.sub(r"生成时间 \d{4}-\d\d-\d\d \d\d:\d\d", "生成时间 <T>", sc.render_manual(card, verified))
        assert md == _norm(EXPECTED / "asset_manual.verified.md")
        assert "> 状态：**已验证**" in md

    def test_nine_blocks_present(self, pack):
        md = sc.render_manual(reference_card(pack), pack)
        for head in ("## 抬头", "## 事件或观测", "## 对象", "## 属性", "## 关系", "## 枚举",
                     "## 约束", "### 数据验证", "### 待裁决"):
            assert head in md, head
        assert "**一句话**：" in md and "（共 24 列）" in md

    def test_format_errors(self):
        assert sc.format_errors([]) == "形式校验通过"
        text = sc.format_errors([{"rule": "守恒", "where": "F001", "message": "没有归属"}])
        assert "形式校验未通过：1 处" in text and "[守恒] F001：没有归属" in text


def test_schema_doc_lists_enumerations():
    doc = sc.card_schema_doc()
    for token in ("proposal（提议）", "static（静态坐实）", "data（数据坐实）", "n:1", "observation",
                  "守恒", "exclude"):
        assert token in doc, token
