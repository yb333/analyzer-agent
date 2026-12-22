"""看证据（ontology_view，本体技能）测试：只读知识草稿、概要、列清单、探查、线索。

本体技能不解析 SQL——这里锁住它的事实全部来自 /analyze 落盘的知识草稿：
    加载契约   草稿缺失/不合形 → DraftError（带 /analyze 的命令）；草稿只读；数据证据在 side-car
    概要       事实在前（资产、步骤、列的构成、键与约束、关联），线索在后，且标明仅供参考
    列清单/探查 按条件筛列、单列全部证据、族候选成员、某一步的事实
    线索       族候选（来源表 × 签名 × 命名形态）、角色线索、身份候选、行类型线索

运行:
    pytest tests/test_ontology_view.py -v
"""

import json
import sys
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

import ontology_view as ov  # noqa: E402
from _golden import make_asset_dir  # noqa: E402

EMPTY_EVIDENCE = {"checks": [], "rows": None, "fields": {}, "errors": []}


@pytest.fixture(scope="module")
def asset_dir(tmp_path_factory) -> Path:
    """模块内共享一份「/analyze 刚跑完」的资产目录（引擎在进程内跑一次，落知识草稿）。"""
    return make_asset_dir(tmp_path_factory.mktemp("asset"))


@pytest.fixture
def dossier(asset_dir) -> dict:
    return ov.load_dossier(asset_dir)


def _by(d: dict) -> dict:
    return {f["name"]: f for f in d["fields"]}


class TestLoadContract:
    """只读契约：知识草稿只读；本体的可变状态在 _internal/ontology/data_evidence.json。"""

    def test_dossier_shape(self, dossier):
        assert set(dossier) == {"schema_version", "provenance", "asset", "fields", "relations", "constraints",
                                "families", "skeleton", "data_evidence"}
        assert dossier["schema_version"] == "dossier/1"
        assert dossier["asset"]["name"] == "DWB_CUST_ASSET_D" and dossier["asset"]["target_full"] == "dws.dwb_cust_asset_d"
        assert len(dossier["fields"]) == 132 and dossier["fields"][0]["id"] == "F001"
        assert dossier["data_evidence"] == EMPTY_EVIDENCE

    def test_missing_draft_is_arg_error_with_analyze_hint(self, tmp_path):
        empty = tmp_path / "DWB_NO_DRAFT"
        empty.mkdir()
        with pytest.raises(ov.DraftError, match="(?s)没有知识草稿.*run\\.py analyze.*--asset-dir"):
            ov.load_dossier(empty)

    def test_bad_inputs_are_rejected(self, tmp_path):
        with pytest.raises(ov.DraftError, match="资产目录不存在"):
            ov.load_dossier(tmp_path / "nope")
        bad = tmp_path / "bad"
        (bad / "_internal").mkdir(parents=True)
        (bad / "_internal" / "knowledge_draft.json").write_text("{not json", encoding="utf-8")
        with pytest.raises(ov.DraftError, match="不是合法 JSON"):
            ov.load_dossier(bad)
        (bad / "_internal" / "knowledge_draft.json").write_text('{"foo": 1}', encoding="utf-8")
        with pytest.raises(ov.DraftError, match="不像知识草稿.*重新 analyze"):
            ov.load_dossier(bad)

    def test_draft_never_written_and_evidence_lives_in_side_car(self, asset_dir):
        draft = ov.draft_path(asset_dir)
        before = draft.read_bytes()
        d = ov.load_dossier(asset_dir)
        d["data_evidence"]["rows"] = 42
        out = ov.save_data_evidence(d, ov.work_dir_of(asset_dir))
        try:
            assert out == asset_dir / "_internal" / "ontology" / "data_evidence.json"
            assert draft.read_bytes() == before
            assert ov.load_dossier(asset_dir)["data_evidence"]["rows"] == 42
            assert "data_evidence" not in ov.load_dossier(asset_dir, with_data=False)
        finally:
            out.unlink()

    def test_manual_goes_next_to_asset_report(self, asset_dir):
        assert ov.manual_path_of(asset_dir) == asset_dir / "asset_manual.md"
        assert ov.work_dir_of(asset_dir) == asset_dir / "_internal" / "ontology"


class TestFactsComeFromTheDraft:
    def test_field_record(self, dossier):
        by = _by(dossier)
        cust_id = by["cust_id"]
        assert (cust_id["lineage_kind"], cust_id["is_pk"], cust_id["is_partition"], cust_id["nullable"]) == (
            "pass_through", True, False, False)
        assert cust_id["physical_sources"] == [{"table": "ods.ods_acct_balance_di", "field": "cust_id",
                                                "step_id": "step_1", "transform": "direct"}]
        assert cust_id["expressions_by_step"] == {"step_2": "t.cust_id AS cust_id"}
        assert by["data_date"]["lineage_kind"] == "constant" and by["data_date"]["is_partition"] is True
        assert by["data_date"]["expressions_by_step"] == {"step_2": "TO_DATE('${P_CYCLE_ID}', 'YYYYMMDD') AS data_date"}
        lvl = by["cust_lvl"]
        assert (lvl["lineage_kind"], lvl["defined_at"], lvl["transform_type"]) == ("derived", "step_2", "pivot")
        assert lvl["expressions_by_step"]["step_2"].startswith("CASE WHEN SUM(CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END) >= 5000000 THEN 'A'")
        assert by["cert_no"]["is_unique"] is True and by["cert_no"]["encryption"] == "SM4"
        assert by["cust_id"]["usage"] == {"join": 2, "where": 0, "group_by": 1}
        assert by["bal_rank_in_region"]["transform_type"] == "window"
        assert by["etl_cycle"]["constant_like"] is True and by["etl_cycle"]["variable_like"] is True
        assert by["data_src"]["constant_like"] is True and by["data_src"]["variable_like"] is False

    def test_relations_cover_every_scope(self, dossier):
        assert [(r["step_id"], r["scope"], r["join_type"]) for r in dossier["relations"]] == [
            ("step_1", "main", "INNER JOIN"), ("step_2", "main", "INNER JOIN")]
        assert ov.relation_text(dossier["relations"][0]) == (
            "[main] INNER JOIN：ods.ods_acct_balance_di.cust_id = ods.ods_cust_info_di.cust_id")
        raw = {"scope": "cte:x", "join_type": "LEFT JOIN", "left": {}, "right": {},
               "condition": "a.k = b.k", "other_conditions": ["b.f = 'Y'"]}
        assert ov.relation_text(raw) == "[cte:x] LEFT JOIN：a.k = b.k（其他条件：b.f = 'Y'）"

    def test_constraints_and_asset_header(self, dossier):
        c = dossier["constraints"]
        assert c["pk"] == ["cust_id", "data_date"] and c["unique_keys"] == [["cert_no", "data_date"]]
        assert c["not_null"] == ["cust_id", "data_date", "region_id"]
        assert [d["rule_number"] for d in c["dq"]] == ["DQ_0001", "DQ_0002", "DQ_0003"]
        assert c["dq_present"] is True and c["ddl_present"] is True
        a = dossier["asset"]
        assert a["table_comment"] == "客户资产日表" and a["partition"] == {"method": "RANGE", "columns": ["data_date"]}
        assert a["distribute_columns"] == ["cust_id"] and a["schedule"]["cron"] == "0 30 2 * * ?"
        assert [(s["step_id"], s["writes_final"], s["group_by"]) for s in a["steps"]] == [
            ("step_1", False, []), ("step_2", True, ["t.cust_id", "t.region_id", "r.region_name", "r.region_lvl"])]

    def test_skeleton_hints(self, dossier):
        sk = dossier["skeleton"]
        # data_date 是常量列，不在 GROUP BY 里：DDL 主键 (cust_id, data_date) 只有一个依据，由模型结合质量规则判断
        assert [(c["names"], c["bases"], c["confirmed"]) for c in sk["identity_candidates"]] == [
            (["cust_id", "data_date"], ["pk"], False),
            (["cust_id", "region_id", "region_lvl", "region_name"], ["group_by"], False),
            (["cert_no", "data_date"], ["unique"], False)]
        assert sk["row_type_hint"]["kind"] == "observation" and sk["row_type_hint"]["confirmed"] is True
        assert [d["rule_number"] for d in sk["dq_unique_rules"]] == ["DQ_0001", "DQ_0002"]
        names = lambda ids: [f["name"] for f in dossier["fields"] if f["id"] in ids]  # noqa: E731
        assert names(sk["technical_field_ids"]) == ["etl_cycle", "etl_time", "data_src", "del_flag"]
        assert names(sk["reference_field_ids"]) == ["cust_id", "region_id"]
        assert names(sk["partition_field_ids"]) == ["data_date"] and sk["merge_steps"] == []

    def test_family_candidates(self, dossier):
        fams = {f["id"]: f for f in dossier["families"]}
        assert len(fams) == 8 and fams["G02"]["member_ids"][:2] == ["F011", "F012"]
        assert fams["G02"]["basis"] == ["same_origin", "same_shape", "same_naming"]
        assert "1:bal" in fams["G02"]["fixed_tokens"] and fams["G02"]["confirmed"] is True
        assert [x["label"] for x in fams["G02"]["axis"]] == ["bon、dep、fnd、ins、loa、wea", "当期、近1月、近12月、近3月"]
        assert fams["G07"]["basis"] == ["same_origin", "same_shape"] and fams["G07"]["axis"] == []
        # 候选只是线索：这里 8 个候选互不重叠，共 114 列；其余 18 列由模型自己归组
        all_members = [i for f in dossier["families"] for i in f["member_ids"]]
        assert len(all_members) == len(set(all_members)) == 114

    def test_naming_and_type_hints(self):
        hint = ov.naming_role_hint
        assert [hint(n) for n in ("dep_bal_cur", "is_hold_dep", "cust_id", "cust_lvl", "etl_time",
                                  "join_date", "cust_name", "xyz")] == [
            "measure", "flag", "identity", "category", "technical", "time", "descriptive", ""]
        assert [ov.type_kind(t) for t in ("DECIMAL(20,2)", "CHAR(1)", "VARCHAR(8)", "DATE", "TIMESTAMP",
                                          "BOOLEAN", "BLOB", "", "GEOGRAPHY")] == [
            "number", "char1", "string", "date", "datetime", "boolean", "binary", "", "other"]


class TestSummary:
    def test_matches_golden(self, dossier):
        assert ov.render_dossier(dossier) == (EXPECTED / "summary.md").read_text(encoding="utf-8")

    def test_facts_first_then_hints(self, dossier):
        md = ov.render_dossier(dossier)
        heads = ["## 资产（事实）", "## 步骤与取数事实", "## 列的构成（事实）", "## 键与约束（事实）",
                 "## 关联（事实：主查询、CTE、子查询里的全部关联）", "## 工具线索（仅供参考", "## 数据检查", "## 下一步"]
        pos = [md.index(h) for h in heads]
        assert pos == sorted(pos) and md.count("\n") <= 300
        hints = md[md.index("## 工具线索"):md.index("## 数据检查")]
        assert "由你判断" in hints and "仅供参考" in hints

    def test_facts_lines(self, dossier):
        md = ov.render_dossier(dossier)
        assert "- 按全链路：有加工 123 · 常量/变量 5 · 全链路直取 4" in md
        assert "- 全链路直取的列（含义不在本资产定义，是借来的）：cust_id, region_id, region_name, region_lvl" in md
        assert "- DDL 主键：cust_id, data_date｜唯一键：(cert_no, data_date)｜非空列：cust_id, data_date, region_id" in md
        assert "- 还没有记录数据检查：以上全部只是静态证据" in md

    def test_recorded_checks_and_truncation(self, dossier):
        dossier["data_evidence"] = {**EMPTY_EVIDENCE, "checks": [{"id": "C001"}, {"id": "C002"}], "rows": 400}
        assert "- 已记录 2 笔检查，行数 400——明细见 `verification_report.md`" in ov.render_dossier(dossier)
        short = ov.render_dossier(dossier, max_lines=20)
        assert "概要超长已截断" in short and short.count("\n") <= 20

    def test_no_ddl_no_dq_is_stated(self, dossier):
        d = json.loads(json.dumps(dossier))
        d["constraints"]["ddl_present"] = False
        d["constraints"]["dq"] = []
        md = ov.render_dossier(d)
        assert "- 未提供 DDL：主键、唯一键、分区、字段类型都以制品包登记和质量规则为准" in md
        assert "- 质量规则：未提供 DQ 制品" in md


class TestFieldListing:
    def test_filters(self, dossier):
        names = lambda rows: [f["name"] for f in rows]  # noqa: E731
        assert names(ov.filter_columns(dossier, from_table="ods_cust_info_di")) == [
            "region_id", "cust_name", "cust_type", "cust_type_name", "cert_no", "branch_id", "join_date", "bal_rank_in_region"]
        assert names(ov.filter_columns(dossier, lineage="pass_through")) == [
            "cust_id", "region_id", "region_name", "region_lvl"]
        assert names(ov.filter_columns(dossier, usage="join")) == ["cust_id", "region_id"]
        assert names(ov.filter_columns(dossier, transform="window")) == ["bal_rank_in_region"]
        assert len(ov.filter_columns(dossier, type_kind="char1")) == 14
        assert len(ov.filter_columns(dossier, hint="measure")) == 99
        assert names(ov.filter_columns(dossier, search="acct_cnt")) == ["acct_cnt"]
        assert ov.filter_columns(dossier, from_table="no_such_table") == []
        assert names(ov.filter_columns(dossier, lineage="constant", hint="technical")) == [
            "etl_cycle", "etl_time", "data_src", "del_flag"]

    def test_render_columns(self, dossier):
        rows = ov.filter_columns(dossier, usage="join")
        md = ov.render_columns(rows, total=len(dossier["fields"]), expressions=True, dossier=dossier)
        assert "# 字段清单（筛出 2 列，共 132 列）" in md
        assert "| F001 | cust_id | 客户ID | VARCHAR(64) | 全链路直取 | — | ods_acct_balance_di | 主布 | 关联2 分组1 | 标识 |" in md
        assert "## 表达式（引擎整理好的原文；怎么理解由你判断）" in md
        truncated = ov.render_columns(dossier["fields"], limit=5)
        assert "另有 127 列未列出" in truncated

    def test_inspect_family_field_step_search(self, dossier):
        fam = ov.inspect_dossier(dossier, family="G02")
        assert fam.startswith("# 族候选 G02（24 列）——仅供参考") and "dep_bal_cur" in fam
        fld = ov.inspect_dossier(dossier, field="F123")
        assert fld.startswith("# 字段 F123：bal_rank_in_region") and "PARTITION BY" in fld
        assert "- 列名线索（仅供参考）：无｜族候选：不在任何族里" in fld
        by_name = ov.inspect_dossier(dossier, field="cust_lvl")
        assert "- 全链路：有加工｜加工类型：pivot｜加工发生在 step_2" in by_name
        assert "- 表达式（step_2）：`CASE WHEN SUM(" in by_name
        assert "族候选：不在任何族里" in by_name
        step = ov.inspect_dossier(dossier, step="step_2")
        assert step.startswith("# 步骤 step_2：dws.dwb_cust_asset_d（目标表）")
        assert "- 分组：t.cust_id、t.region_id、r.region_name、r.region_lvl" in step
        assert "  - [main] INNER JOIN：dws.tmp_cust_asset_detail.region_id = ods.dim_region.region_id" in step
        hits = ov.inspect_dossier(dossier, search="hold")
        assert "is_hold_dep" in hits and "字段清单（筛出 12 列" in hits
        for bad in ({"family": "G99"}, {"field": "F999"}, {"step": "step_9"}):
            assert ov.inspect_dossier(dossier, **bad).startswith("未找到")

    def test_find_column(self, dossier):
        assert ov.find_column(dossier, "f001")["name"] == "cust_id"
        assert ov.find_column(dossier, "Cust_ID ")["id"] == "F001"
        assert ov.find_column(dossier, "nope") is None
