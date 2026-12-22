"""本体卡（ontology_card，本体技能）测试：空骨架、六条形式校验、状态、渲染。

卡由模型从头写。参考卡（_reference_card：我充当模型手写的卡）静态时必须 0 错误、是草稿；
做完数据检查后把有检查支撑的判断升到「数据坐实」，必须 0 错误、是已验证；渲染结果与
expected/ 下的黄金快照逐行一致。六条不变量各自有正反用例。

运行:
    pytest tests/test_ontology_card.py -v
"""

import copy
import re
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANALYZER_REF = PROJECT_ROOT / "dws-pipeline-analyzer" / "references"
ONTOLOGY_REF = PROJECT_ROOT / "dws-asset-ontology" / "references"
ONT_FIX = PROJECT_ROOT / "tests" / "fixtures" / "ontology"
sys.path.insert(0, str(ANALYZER_REF))
sys.path.insert(0, str(ONTOLOGY_REF))
sys.path.insert(0, str(ONT_FIX))

import ontology_card as oc  # noqa: E402
from _golden import build_pack, log_all_checks  # noqa: E402
from _reference_card import reference_card  # noqa: E402
from _sqlite_sim import make_db  # noqa: E402

EXPECTED = ONT_FIX / "expected"


@pytest.fixture
def pack():
    return build_pack()


@pytest.fixture
def verified(dup=False):
    p = build_pack()
    log_all_checks(p, make_db(dup=dup))
    return p


@pytest.fixture
def refuted():
    p = build_pack()
    log_all_checks(p, make_db(dup=True))
    return p


def _fid(pack, name):
    return next(f["id"] for f in pack["fields"] if f["name"] == name)


def _rules(card, pack):
    return sorted({e["rule"] for e in oc.validate_card(card, pack)})


def _of_rule(card, pack, rule):
    return [e for e in oc.validate_card(card, pack) if e["rule"] == rule]


def _norm(md: str) -> str:
    return re.sub(r"生成时间 \d{4}-\d\d-\d\d \d\d:\d\d", "生成时间 <T>", md)


class TestSkeleton:
    def test_skeleton_is_empty_but_well_formed(self, pack):
        sk = oc.card_skeleton(pack)
        assert sk["asset"] == "DWB_CUST_ASSET_D" and sk["one_sentence"] == ""
        assert sk["row_type"] == {"kind": "unknown", "grain_fields": [], "time_basis": "",
                                  "evidence": [], "confirmation": "proposal"}
        assert all(sk[k] == [] for k in ("objects", "properties", "relations", "enums",
                                         "constraints", "technical_fields", "pending"))
        # 空骨架没有替模型做任何判断：除了「还没填」，只剩「字段没归属」
        assert set(_rules(sk, pack)) == {"形状", "守恒"}
        assert len(_of_rule(sk, pack, "守恒")) == 132

    def test_schema_doc(self):
        doc = oc.card_schema_doc()
        for token in ("proposal（提议）", "static（静态坐实）", "data（数据坐实）", "n:1", "observation",
                      "unknown", "守恒", "--stage checks", "自己把几列归成一族"):
            assert token in doc, token


class TestReferenceCard:
    def test_static_card_passes_as_draft(self, pack):
        card = reference_card(pack)
        assert oc.validate_card(card, pack) == []
        st = oc.card_status(card, pack)
        assert st["status"] == "draft" and st["valid"]
        assert st["mandatory"] == {"rows": False, "grain_unique": None, "grain_done": False,
                                   "verified": False, "check_count": 0}

    def test_model_groups_fields_on_its_own(self, pack):
        """参考卡里有模型自己归的组（不靠族候选）：校验只看守恒，不看是不是工具的族。"""
        card = reference_card(pack)
        own = [p for p in card["properties"] if p.get("fields") and len(p["fields"]) > 1]
        assert {p["name"] for p in own} >= {"客户基本信息（借来的）", "区域信息（借来的）", "首次/最近交易日期"}
        assert _of_rule(card, pack, "守恒") == []

    def test_data_card_passes_as_verified(self, verified):
        card = reference_card(verified, with_data=True)
        assert oc.validate_card(card, verified) == []
        st = oc.card_status(card, verified)
        assert st["status"] == "verified" and st["mandatory"]["check_count"] == 10

    def test_data_card_without_checks_is_rejected(self, pack):
        card = reference_card(pack, with_data=True)
        assert set(_rules(card, pack)) == {"等级不可升"}            # 没有检查记录，data 一律退回
        assert {e["where"] for e in oc.validate_card(card, pack)} >= {
            "row_type", "objects[0]", "relations[0]", "constraints[0]", "constraints[2]"}
        # 枚举取值同样只认检查记录里记下的实际取值
        card["enums"].append({"field": _fid(pack, "cust_lvl"), "name": "客户等级", "source": "data",
                              "values": [{"value": "A", "label": "A"}], "confirmation": "static"})
        assert [e["rule"] for e in oc.validate_card(card, pack) if e["where"] == "enums[1]"] == ["名实"]


class TestConservation:
    def test_missing_field(self, pack):
        card = reference_card(pack)
        card["properties"] = [p for p in card["properties"] if p.get("name") != "各产品交易笔数"]
        errs = _of_rule(card, pack, "守恒")
        assert len(errs) == 24 and all("没有归属" in e["message"] for e in errs)

    def test_one_column_left_out_of_a_group(self, pack):
        card = reference_card(pack)
        grp = next(p for p in card["properties"] if p["name"] == "客户基本信息（借来的）")
        grp["fields"] = [i for i in grp["fields"] if i != _fid(pack, "branch_id")]
        errs = _of_rule(card, pack, "守恒")
        assert [e["where"] for e in errs] == ["F009"] and "没有归属" in errs[0]["message"]

    def test_duplicate_property(self, pack):
        card = reference_card(pack)
        dup = next(p for p in card["properties"] if p.get("fields") == [_fid(pack, "cust_lvl")])
        card["properties"].append(copy.deepcopy(dup))
        errs = _of_rule(card, pack, "守恒")
        assert len(errs) == 1 and "重复归属" in errs[0]["message"]

    def test_skeleton_field_not_relisted(self, pack):
        card = reference_card(pack)
        card["properties"].append({"fields": [_fid(pack, "data_date")], "role": "time",
                                   "name": "数据日期", "confirmation": "static"})
        card["properties"].append({"fields": [_fid(pack, "etl_time")], "role": "technical",
                                   "name": "加工时间", "confirmation": "static"})
        errs = _of_rule(card, pack, "守恒")
        assert len(errs) == 2 and all("已在骨架里" in e["message"] for e in errs)

    def test_family_exclude_frees_a_member(self, pack):
        card = reference_card(pack)
        fam_entry = next(p for p in card["properties"] if p.get("family") == "G02")
        assert _of_rule(card, pack, "守恒") == []
        member = _fid(pack, "dep_bal_cur")
        fam_entry["exclude"] = [member]
        card["properties"].append({"fields": [member], "role": "measure", "name": "存款当期余额（单独口径）",
                                   "confirmation": "static"})
        assert _of_rule(card, pack, "守恒") == []
        card["properties"].pop()                       # 排除了却没另归一处 → 没有归属
        assert [e["where"] for e in _of_rule(card, pack, "守恒")] == ["F011"]

    def test_property_needs_family_or_fields(self, pack):
        card = reference_card(pack)
        card["properties"].append({"role": "measure", "name": "孤儿", "confirmation": "static"})
        assert any("family 与 fields 必须且只能填一个" in e["message"] for e in oc.validate_card(card, pack))
        card["properties"][-1]["fields"] = []
        assert any("字段清单不能为空" in e["message"] for e in oc.validate_card(card, pack))


class TestReferences:
    def test_unknown_ids_and_family(self, pack):
        card = reference_card(pack)
        n = len(card["properties"])
        card["properties"].append({"fields": ["F999"], "role": "measure", "name": "幽灵", "confirmation": "static"})
        card["properties"].append({"family": "G99", "role": "measure", "name": "幽灵族", "confirmation": "static"})
        errs = _of_rule(card, pack, "引用完整")
        assert {e["where"] for e in errs} == {f"properties[{n}].fields", f"properties[{n + 1}].family"}

    def test_wrong_asset_name(self, pack):
        card = reference_card(pack)
        card["asset"] = "OTHER"
        assert set(_rules(card, pack)) == {"引用完整"}


class TestNoUpgrade:
    def test_row_type_data_without_check(self, pack):
        card = reference_card(pack)
        card["row_type"]["confirmation"] = "data"
        errs = _of_rule(card, pack, "等级不可升")
        assert [e["where"] for e in errs] == ["row_type"] and "唯一性检查记录" in errs[0]["message"]

    def test_row_type_data_refuted_by_data(self, refuted):
        """查过了，但数据说这组键不唯一：更不能写数据坐实。"""
        card = reference_card(refuted, with_data=True)
        errs = _of_rule(card, refuted, "等级不可升")
        assert {e["where"] for e in errs} == {"row_type", "objects[0]", "constraints[0]", "constraints[1]"}
        assert all("被数据否证" in e["message"] for e in errs)      # 重复行的证件号也重复
        assert oc.card_status(card, refuted, errors=[])["status"] == "draft"

    def test_human_is_not_open_to_model(self, pack):
        card = reference_card(pack)
        card["objects"][0]["confirmation"] = "human"
        assert any("定案由人" in e["message"] for e in oc.validate_card(card, pack))

    def test_property_cannot_be_data(self, pack):
        card = reference_card(pack)
        next(p for p in card["properties"] if p.get("family") == "G02")["confirmation"] = "data"
        assert "proposal / static" in _of_rule(card, pack, "等级不可升")[0]["message"]

    def test_object_identity_in_observation_table(self, verified):
        """快照表里客户每天重复：没单独查过 cust_id 唯一，但「身份 + 时间」成立即可。"""
        card = reference_card(verified, with_data=True)
        assert _of_rule(card, verified, "等级不可升") == []
        card["row_type"]["kind"] = "object"
        assert [e["where"] for e in _of_rule(card, verified, "等级不可升")] == ["objects[0]"]

    def test_relation_needs_ref_integrity_check(self, pack, verified):
        card = reference_card(verified, with_data=True)
        assert _of_rule(card, verified, "等级不可升") == []
        assert [e["where"] for e in _of_rule(card, pack, "等级不可升") if e["where"].startswith("relations")] \
            == ["relations[0]"]

    def test_constraints_need_matching_checks(self, pack, verified):
        card = reference_card(pack)
        for c in card["constraints"]:
            c["confirmation"] = "data"
        where = {e["where"] for e in _of_rule(card, pack, "等级不可升")}
        assert where == {"constraints[0]", "constraints[1]", "constraints[2]", "constraints[3]"}
        card2 = reference_card(verified, with_data=True)
        assert _of_rule(card2, verified, "等级不可升") == []

    def test_not_null_refuted_by_nulls(self, verified):
        card = reference_card(verified, with_data=True)
        card["constraints"].append({"kind": "not_null", "text": "联系电话非空",
                                    "fields": [_fid(verified, "contact_phone")], "confirmation": "data"})
        errs = _of_rule(card, verified, "等级不可升")
        assert [e["where"] for e in errs] == ["constraints[4]"] and "非空" in errs[0]["message"]
        card["constraints"][-1]["confirmation"] = "static"
        assert _of_rule(card, verified, "等级不可升") == []


class TestEnumsAndShapes:
    def test_value_must_have_basis(self, pack):
        card = reference_card(pack)
        card["enums"][0]["values"].append({"value": "政府", "label": "政府"})
        errs = _of_rule(card, pack, "名实")
        assert len(errs) == 1 and "政府" in errs[0]["message"] and errs[0]["where"] == "enums[0]"

    def test_values_from_checks_are_a_basis(self, verified):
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
        errs = oc.validate_card(card, pack)
        assert {e["where"] for e in errs} >= {"enums[0].values", "enums[0].source"}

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
        assert [e["where"] for e in _of_rule(card, pack, "枚举合法")] == [where]

    def test_pending_and_required_shapes(self, pack):
        card = reference_card(pack)
        card["pending"].append({"kind": "note", "text": "随便记一笔"})
        card["pending"].append({"kind": "question", "text": ""})
        card["one_sentence"] = ""
        del card["objects"][0]["identity_fields"]
        errs = oc.validate_card(card, pack)
        assert {e["where"] for e in errs} == {"pending[2].kind", "pending[3].text",
                                              "one_sentence", "objects[0].identity_fields"}


class TestRender:
    def test_static_manual_matches_golden(self, pack):
        md = _norm(oc.render_manual(reference_card(pack), pack))
        assert md == _norm((EXPECTED / "asset_manual.static.md").read_text(encoding="utf-8"))
        assert "> 状态：**草稿**" in md and "尚未记录任何数据检查" in md

    def test_verified_manual_matches_golden(self, verified):
        md = _norm(oc.render_manual(reference_card(verified, with_data=True), verified))
        assert md == _norm((EXPECTED / "asset_manual.verified.md").read_text(encoding="utf-8"))
        assert "> 状态：**已验证**" in md and "C008 非空（contact_phone）" in md

    def test_nine_blocks_present(self, pack):
        md = oc.render_manual(reference_card(pack), pack)
        for head in ("## 抬头", "## 事件或观测", "## 对象", "## 属性", "## 关系", "## 枚举",
                     "## 约束", "### 数据检查", "### 待裁决"):
            assert head in md, head
        assert "客户基本信息（借来的） | 描述 |" in md and "cust_name, cust_type, cert_no, branch_id" in md

    def test_format_errors(self):
        assert oc.format_errors([]) == "形式校验通过"
        text = oc.format_errors([{"rule": "守恒", "where": "F001", "message": "没有归属"}])
        assert "形式校验未通过：1 处" in text and "[守恒] F001：没有归属" in text
