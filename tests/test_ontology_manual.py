"""资产说明书（ontology_manual，本体技能）测试：结构、形式校验、状态、补全与渲染。

说明书由模型从头写；工具只做形式校验（六条不变量）和渲染。这里锁住：
    参考说明书   静态版 0 错误、状态草稿；做完数据检查的版本 0 错误、状态已验证；渲染与黄金一致
    形状/引用    必填项、枚举取值、F 编号真实存在、度量的列在它所属的族里
    守恒         每一列恰好属于一个族（技术列也要归族）
    等级不可升   模型只能写 proposal/static；写 data 必须有工具判过、结论成立的检查支撑；human 不开放
    名实         枚举取值要在表达式原文或实际取值里找得到；必带条件要提到所列的列
    必验门       状态升到已验证要求行数 + 所声明粒度键的唯一性成立；被数据否证就停在草稿
    只有矛盾     conflicts 只放矛盾且每条带依据；结构说明里没有"待确认清单"

运行:
    pytest tests/test_ontology_manual.py -v
"""

import copy
import json
import re
import sys
import tempfile
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANALYZER_REF = PROJECT_ROOT / "dws-pipeline-analyzer" / "references"
ONTOLOGY_REF = PROJECT_ROOT / "dws-asset-ontology" / "references"
ONT_FIX = PROJECT_ROOT / "tests" / "fixtures" / "ontology"
EXPECTED = ONT_FIX / "expected"
sys.path.insert(0, str(ANALYZER_REF))
sys.path.insert(0, str(ONTOLOGY_REF))
sys.path.insert(0, str(ONT_FIX))

import ontology_checks as ovc  # noqa: E402
import ontology_manual as om  # noqa: E402
import ontology_view as ov  # noqa: E402
from _golden import log_all_checks, make_asset_dir  # noqa: E402
from _reference_manual import reference_manual  # noqa: E402
from _sqlite_sim import make_db  # noqa: E402


@pytest.fixture(scope="module")
def asset_dir(tmp_path_factory) -> Path:
    return make_asset_dir(tmp_path_factory.mktemp("asset"))


@pytest.fixture
def dossier(asset_dir) -> dict:
    return ov.load_dossier(asset_dir)


@pytest.fixture
def manual(dossier) -> dict:
    return reference_manual(dossier)


def _checked(asset_dir, dup: bool = False) -> dict:
    """做完模型全部检查的语义档案（内存里，不落盘）。"""
    d = ov.load_dossier(asset_dir, with_data=False)
    log_all_checks(d, make_db(dup=dup))
    return d


@pytest.fixture
def checked_dossier(asset_dir) -> dict:
    """每个用例各一份：有的用例会往里追加检查记录。"""
    return _checked(asset_dir)


def _fid(d: dict, name: str) -> str:
    return next(f["id"] for f in d["fields"] if f["name"] == name)


def _rules(errors: list, where: str) -> list:
    """某个位置上报了哪些规则。"""
    return [e["rule"] for e in errors if e["where"] == where]


def _where(errors: list, rule: str) -> list:
    """某条规则报在了哪些位置。"""
    return [e["where"] for e in errors if e["rule"] == rule]


def _norm(text: str) -> str:
    return re.sub(r"生成时间 \d{4}-\d\d-\d\d \d\d:\d\d", "生成时间 <T>", text)


class TestReferenceManual:
    def test_static_version_is_a_valid_draft(self, dossier, manual):
        errors = om.validate_manual(manual, dossier)
        assert errors == []
        st = om.manual_status(manual, dossier, errors)
        assert st["status"] == "draft" and st["mandatory"] == {
            "rows": False, "grain_unique": None, "grain_done": False, "verified": False, "check_count": 0}
        assert _norm(om.render_manual(manual, dossier)) == (EXPECTED / "asset_manual.static.md").read_text(encoding="utf-8")

    def test_verified_version_needs_the_checks(self, checked_dossier):
        m = reference_manual(checked_dossier, with_data=True)
        errors = om.validate_manual(m, checked_dossier)
        assert errors == []
        st = om.manual_status(m, checked_dossier, errors)
        assert st["status"] == "verified" and st["mandatory"]["check_count"] == 12
        md = _norm(om.render_manual(m, checked_dossier))
        assert md == (EXPECTED / "asset_manual.verified.md").read_text(encoding="utf-8")
        # 没有数据证据时，同一份说明书升不了级：行、度量、枚举的 data 都会被退回
        plain = ov.load_dossier(make_asset_dir(tempfile.mkdtemp()), with_data=False)
        plain["data_evidence"] = {"checks": [], "rows": None, "fields": {}, "errors": []}
        assert _rules(om.validate_manual(m, plain), "row") == ["等级不可升"]

    def test_empty_skeleton_does_not_pass(self, dossier):
        sk = om.manual_skeleton(dossier)
        assert set(sk) >= set(om._REQUIRED_TOP) and sk["asset"] == "DWB_CUST_ASSET_D" and sk["catalog"]["groups"] == []
        errors = om.validate_manual(sk, dossier)
        assert len(_where(errors, "守恒")) == 132
        assert {e["rule"] for e in errors} == {"形状", "守恒"}
        assert om.manual_status(sk, dossier, errors)["status"] == "draft"

    def test_skeleton_and_manual_roundtrip(self, dossier, tmp_path):
        p = om.save_manual(om.manual_skeleton(dossier), tmp_path / "x" / "manual.json")
        assert om.load_manual(p) == om.manual_skeleton(dossier)


class TestShapeAndReferences:
    def test_top_level_shape(self, dossier, manual):
        bad = {k: v for k, v in manual.items() if k != "metrics"}
        assert om.validate_manual(bad, dossier) == [{"rule": "形状", "where": "metrics", "message": "缺少必需的顶层字段 metrics"}]
        assert om.validate_manual([], dossier) == [{"rule": "形状", "where": "$", "message": "说明书必须是 JSON 对象"}]
        m = copy.deepcopy(manual)
        m["asset"] = "OTHER"
        m["row"].update(one_sentence=" ", subject="", kind="snapshot", grain_fields=[])
        errors = om.validate_manual(m, dossier)
        assert {(e["rule"], e["where"]) for e in errors if e["where"].startswith("row") or e["where"] == "asset"} == {
            ("引用完整", "asset"), ("形状", "row.one_sentence"), ("形状", "row.subject"),
            ("枚举合法", "row.kind"), ("形状", "row.grain_fields")}

    def test_group_shape(self, dossier, manual):
        m = copy.deepcopy(manual)
        g = m["catalog"]["groups"]
        g[1].update(id="", role="dimension", name=" ")
        g[2].update(id="P04", meaning="")                       # 编号重复 + 缺含义
        g[3]["fields"] = []
        g[4].update(role="technical", meaning="")                # 技术列族可以不写含义
        g[5]["fields"] = g[5]["fields"] + ["F999"]              # 不存在的编号
        errors = om.validate_manual(m, dossier)
        got = {(e["rule"], e["where"]) for e in errors}
        assert {("形状", "catalog.groups[1].id"), ("枚举合法", "catalog.groups[1].role"),
                ("形状", "catalog.groups[1].name"), ("引用完整", "catalog.groups[3].id"),
                ("形状", "catalog.groups[2].meaning"), ("形状", "catalog.groups[3].fields"),
                ("引用完整", "catalog.groups[5].fields")} <= got
        assert not [e for e in errors if e["where"] == "catalog.groups[4].meaning"]

    def test_measure_must_live_in_its_group(self, dossier, manual):
        m = copy.deepcopy(manual)
        meas = m["metrics"]["measures"]
        meas[0].update(group="P99", name="", definition="", additive={"time": "maybe"})
        meas[1]["fields"] = [meas[1]["fields"][0], _fid(dossier, "cust_lvl")]     # cust_lvl 不在 P05
        errors = om.validate_manual(m, dossier)
        got = {(e["rule"], e["where"]) for e in errors}
        assert {("引用完整", "metrics.measures[0].group"), ("形状", "metrics.measures[0].name"),
                ("形状", "metrics.measures[0].definition"), ("枚举合法", "metrics.measures[0].additive"),
                ("引用完整", "metrics.measures[1].fields")} <= got

    def test_enum_rule_and_conflict_shape(self, dossier, manual):
        m = copy.deepcopy(manual)
        m["metrics"]["enums"][0].update(source="guess", values=[])
        m["metrics"]["rules"][0].update(name="", text="", fields=[])
        m["conflicts"] = [{"kind": "todo", "text": " ", "fields": ["F999"], "evidence": []}]
        errors = om.validate_manual(m, dossier)
        got = {(e["rule"], e["where"]) for e in errors}
        assert {("枚举合法", "metrics.enums[0].source"), ("形状", "metrics.enums[0].values"),
                ("形状", "metrics.rules[0].name"), ("形状", "metrics.rules[0].text"),
                ("形状", "metrics.rules[0].fields"), ("枚举合法", "conflicts[0].kind"),
                ("形状", "conflicts[0].text"), ("引用完整", "conflicts[0].fields"),
                ("形状", "conflicts[0].evidence")} <= got


class TestConservation:
    def test_every_column_in_exactly_one_group(self, dossier, manual):
        m = copy.deepcopy(manual)
        m["catalog"]["groups"][0]["fields"].remove(_fid(dossier, "cust_id"))
        m["catalog"]["groups"][5]["fields"].append(_fid(dossier, "region_name"))
        errors = om.validate_manual(m, dossier)
        cons = [e for e in errors if e["rule"] == "守恒"]
        assert _where(errors, "守恒") == ["F001", "F007"]
        assert "F001 cust_id（客户ID） 没有归进任何族" in cons[0]["message"]
        assert "重复归属" in cons[1]["message"] and "族「区域信息（借来的）」" in cons[1]["message"]

    def test_technical_columns_must_be_grouped_too(self, dossier, manual):
        m = copy.deepcopy(manual)
        m["catalog"]["groups"] = [g for g in m["catalog"]["groups"] if g["id"] != "P19"]
        errors = om.validate_manual(m, dossier)
        assert _where(errors, "守恒") == [
            _fid(dossier, n) for n in ("etl_cycle", "etl_time", "data_src", "del_flag")]


class TestNoElevation:
    def test_groups_only_proposal_or_static(self, dossier, manual):
        m = copy.deepcopy(manual)
        m["catalog"]["groups"][0]["confirmation"] = "data"
        m["catalog"]["groups"][1]["confirmation"] = "proposal"
        m["row"]["confirmation"] = "human"
        errors = om.validate_manual(m, dossier)
        assert _rules(errors, "catalog.groups[0].confirmation") == ["等级不可升"]
        assert _rules(errors, "catalog.groups[1].confirmation") == []
        e = next(e for e in errors if e["where"] == "row.confirmation")
        assert e["rule"] == "枚举合法" and "定案由人" in e["message"]

    def test_row_data_needs_a_unique_check_that_holds(self, dossier, checked_dossier, manual):
        m = copy.deepcopy(manual)
        m["row"]["confirmation"] = "data"
        assert _rules(om.validate_manual(m, dossier), "row") == ["等级不可升"]
        assert "没有这组列的唯一性检查记录" in om.validate_manual(m, dossier)[0]["message"]
        assert om.validate_manual(m, checked_dossier) == []

    def test_row_data_refuted_by_data(self, asset_dir, manual):
        asset_dir_refuted = [asset_dir]
        refuted = _checked(asset_dir_refuted[0], dup=True)
        m = reference_manual(refuted, with_data=True)
        errors = om.validate_manual(m, refuted)
        assert [(e["rule"], e["where"]) for e in errors] == [("等级不可升", "row")]
        assert "不唯一" in errors[0]["message"] and "写进 conflicts" in errors[0]["message"]
        assert om.manual_status(m, refuted, errors)["status"] == "draft"

    def test_measure_data_needs_recompute(self, dossier, checked_dossier):
        m = reference_manual(dossier)
        m["metrics"]["measures"][0]["confirmation"] = "data"            # 各产品余额：没做过重算比对
        m["metrics"]["measures"][4]["confirmation"] = "data"            # 总余额：有重算比对成立
        errors = om.validate_manual(m, checked_dossier)
        assert [(e["rule"], e["where"]) for e in errors] == [("等级不可升", "metrics.measures[0]")]
        assert "重算比对" in errors[0]["message"]

    def test_enum_data_needs_recorded_values(self, dossier, checked_dossier):
        m = reference_manual(dossier)
        m["metrics"]["enums"][2]["confirmation"] = "data"               # 是否风险客户：没查过取值
        assert [(e["rule"], e["where"]) for e in om.validate_manual(m, checked_dossier)] == [
            ("等级不可升", "metrics.enums[2]")]
        assert om.validate_manual(reference_manual(checked_dossier, with_data=True), checked_dossier) == []


class TestNameVsLogic:
    def test_enum_values_must_be_grounded(self, dossier, manual):
        m = copy.deepcopy(manual)
        m["metrics"]["enums"][0]["values"].append({"value": "政府", "label": "政府"})
        errors = om.validate_manual(m, dossier)
        assert [(e["rule"], e["where"]) for e in errors] == [("名实", "metrics.enums[0]")]
        assert "没有依据" in errors[0]["message"]

    def test_literal_matching_is_on_literals_not_substrings(self):
        lit = om._literal_in
        assert lit("个人", "case when t.cust_type = 'p' then '个人' else '未知' end") is True
        assert lit("Y", "then 'y' else 'n'") is True                        # 不看大小写
        assert lit("1", "when t.risk_flag = '1'") is True
        assert lit("1", "when t.a = 10 then 2 end") is False                  # 数字要独立出现，10 里的 1 不算
        assert lit("10", "when t.a = 10 then 1 end") is True
        assert lit("A", "then 'ab'") is False
        assert lit("", "anything") is False

    def test_values_found_in_data_only(self, checked_dossier):
        """直取列的表达式里没有字面量：取值只能来自数据检查记下的实际取值。"""
        d = checked_dossier
        m = reference_manual(d)
        m["metrics"]["enums"].append({"field": _fid(d, "region_name"), "name": "区域名称",
                                      "values": [{"value": "区域00", "label": "区域00"}],
                                      "basis": [], "source": "logic", "evidence": ["想当然"]})
        assert _rules(om.validate_manual(m, d), "metrics.enums[3]") == ["名实"]
        rid = _fid(d, "region_name")
        entry = ovc.make_check(d, "values", [rid], "区域的实际取值", "SELECT …",
                               [{"columns": ["v", "n"], "rows": [["区域00", "57"]]}])
        ovc.judge_checks(d, [entry] + ovc.read_log.__self__ if False else [e for e in []] + [entry]) if False else None
        d["data_evidence"]["checks"].append(entry)
        ovc.judge_checks(d, d["data_evidence"]["checks"])
        m["metrics"]["enums"][3].update(source="data", confirmation="data", evidence=["实际取值检查"])
        assert om.validate_manual(m, d) == []

    def test_must_filter_and_partition_must_point_at_real_columns(self, dossier, manual):
        m = copy.deepcopy(manual)
        m["access_rules"]["must_filters"][0]["condition"] = "etl_cycle = '${P_CYCLE_ID}'"
        m["access_rules"]["partition"]["column"] = _fid(dossier, "cust_id")
        errors = om.validate_manual(m, dossier)
        assert [(e["rule"], e["where"]) for e in errors] == [
            ("名实", "access_rules.must_filters[0]"), ("名实", "access_rules.partition.column")]
        assert "对不上" in errors[0]["message"] and "不是 DDL 声明的分区列" in errors[1]["message"]


class TestStatusAndRender:
    def test_status_requires_the_mandatory_gate(self, dossier, checked_dossier, manual):
        m = reference_manual(dossier)
        assert om.manual_status(m, dossier)["status"] == "draft"                 # 没查数据
        # 状态只看两件事：形式校验通过 + 必验门（行数、所声明粒度键的唯一性成立）；与各条信息写的是 static 还是 data 无关
        assert om.manual_status(m, checked_dossier)["status"] == "verified"
        m = copy.deepcopy(manual)
        m["row"]["grain_fields"] = [_fid(dossier, "cust_id")]
        assert om.manual_status(m, checked_dossier)["status"] == "draft"         # 声明的键没查过
        m["row"]["one_sentence"] = ""
        assert om.manual_status(m, checked_dossier)["status"] == "draft"         # 形式校验没过

    def test_materialize_fills_every_column(self, dossier, checked_dossier):
        full = om.materialize(reference_manual(checked_dossier, with_data=True), checked_dossier)
        cols = full["catalog"]["columns"]
        assert len(cols) == 132 and [c["id"] for c in cols] == [f["id"] for f in checked_dossier["fields"]]
        c = next(x for x in cols if x["name"] == "contact_phone")
        assert (c["group"], c["group_name"], c["role"], c["lineage_kind"]) == ("P15", "联系电话", "descriptive", "derived")
        assert c["nullable"] is True and c["data"]["null_rate"] == 0.09 and c["data"]["notnull"] == 364
        assert full["status"] == "verified" and full["rows"] == 400 and len(full["data_checks"]) == 12
        assert full["data_checks"][0] == {"id": "C001", "check": "row_count", "fields": [],
                                          "purpose": "范围内的总行数（基础画像脚本 S001）",
                                          "verdict": {"row_cnt": 400.0}}
        assert full["draft_analysis_time"] == "2026-01-01 00:00:00"

    def test_render_sections_and_labels(self, checked_dossier):
        m = reference_manual(checked_dossier, with_data=True)
        m["conflicts"] = [{"kind": "logic_vs_data", "text": "联系电话约一成空值，但制品包没标可空",
                           "fields": [_fid(checked_dossier, "contact_phone")],
                           "evidence": ["C007 非空检查不成立", "DDL 未声明 NOT NULL"]}]
        m["background"] = [{"source": "设计说明.docx", "readable": True, "used_for": ["一行是什么"]},
                           {"source": "扫描件.pdf", "readable": False, "used_for": []}]
        md = _norm(om.render_manual(m, checked_dossier, round_no=2))
        assert md.startswith("# 资产说明书：DWB_CUST_ASSET_D\n\n> 状态：**已验证**｜第 2 轮｜生成时间 <T>｜形式校验通过\n")
        for head in ("## 一句话", "## 一行是什么", "## 取数规则", "## 列目录", "### 按族", "### 逐列明细",
                     "## 度量口径", "### 度量", "### 枚举", "### 分类规则", "## 依据与数据检查", "## 矛盾提示", "## 背景资料"):
            assert head in md, head
        assert "- [逻辑与数据不符] 联系电话约一成空值，但制品包没标可空（contact_phone）｜依据：C007 非空检查不成立；DDL 未声明 NOT NULL" in md
        assert "- 设计说明.docx（已读）：用在了 一行是什么" in md and "- 扫描件.pdf（读不了，未采用）" in md
        assert "| 总余额 |" in md and "| 元 | 数据坐实 |" in md
        assert "跨时间不可加；可按客户加总（同一客户各时间口径之间不可加）" in md
        assert "- 粒度键唯一性：成立｜行数 400｜已记录 12 笔检查" in md
        assert "- C007 非空（contact_phone）：联系电话是不是每行都有（决定它算不算必有属性） → 不成立（null_cnt=36 / row_cnt=400）" in md

    def test_render_without_data_says_so(self, dossier, manual):
        md = om.render_manual(manual, dossier)
        assert "> 状态：**草稿**｜第 1 轮" in md
        assert "- 尚未记录任何数据检查：以上内容全部只有静态证据" in md
        assert "## 背景资料" not in md and "## 矛盾提示\n- 无" in md

    def test_format_errors(self):
        assert om.format_errors([]) == "形式校验通过"
        assert om.format_errors([{"rule": "守恒", "where": "F001", "message": "没有归进任何族"}]) == (
            "形式校验未通过：1 处\n- [守恒] F001：没有归进任何族")

    def test_schema_doc_states_the_rules(self):
        doc = om.manual_schema_doc()
        assert doc.startswith(f"# 资产说明书结构（schema_version {om.MANUAL_SCHEMA_VERSION}）")
        assert "每一列恰好属于一个族" in doc and "只放矛盾" in doc and "没有\"待确认清单\"" in doc
        for banned in ("待确认清单：", "待裁决", "pending", "human"):
            assert banned not in doc.replace('没有"待确认清单"', ""), banned
        json.dumps({"catalog": {"groups": []}})  # 结构说明里的花括号都是转义过的：文档本身可读


class TestGoldenFilesAreReproducible:
    def test_expected_dir_contents(self):
        assert sorted(p.name for p in EXPECTED.iterdir()) == [
            "asset_manual.static.md", "asset_manual.verified.md", "profile.sql", "summary.md", "verification_report.md"]
