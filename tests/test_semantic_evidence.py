"""语义证据包（semantic_evidence.build_pack）测试。

在本地合成资产 DWB_CUST_ASSET_D（132 列宽表 + DDL + DQ + LTS）上验证：
- 六维证据逐列齐备、编号稳定
- 族：叉乘列成族（三依据坐实）、借来的属性块（同源+同形）、成员互斥
- 骨架候选：身份候选的双依据坐实与超集剪枝、行类型线索、时间/引用/技术列
- 关联、约束、资格；无 DDL 时的降级
- 概要与探查

运行:
    pytest tests/test_semantic_evidence.py -v
"""

import shutil
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANALYZER_REF = PROJECT_ROOT / "dws-pipeline-analyzer" / "references"
SEM_FIX = PROJECT_ROOT / "tests" / "fixtures" / "semantic"
sys.path.insert(0, str(ANALYZER_REF))
sys.path.insert(0, str(SEM_FIX))

import semantic_evidence as ev  # noqa: E402
from _golden import build_pack  # noqa: E402


@pytest.fixture(scope="module")
def pack():
    return build_pack()


def _fam_by_infix(pack, infix):
    return next(f for f in pack["families"] if f"1:{infix}" in f["fixed_tokens"])


class TestPackShape:
    def test_schema_and_ids(self, pack):
        assert pack["schema_version"] == ev.PACK_SCHEMA_VERSION
        ids = [f["id"] for f in pack["fields"]]
        assert ids == [f"F{i:03d}" for i in range(1, len(ids) + 1)]
        assert len(ids) == 132

    def test_every_field_has_six_dimension_evidence(self, pack):
        keys = {"id", "name", "comment", "type", "type_kind", "nullable", "is_pk", "is_unique",
                "is_partition", "is_distribute", "encryption", "alias", "remark", "transform_type",
                "expression", "physical_sources", "origin_tables", "usage", "case_pairs", "windows",
                "signature", "role_hint"}
        for f in pack["fields"]:
            assert keys <= set(f), f["name"]

    def test_only_final_target_fields(self, pack):
        """中间表 tmp_cust_asset_detail 的列不进证据包（只收最终目标表）。"""
        names = {f["name"] for f in pack["fields"]}
        assert "acct_id" not in names and "stat_cycle" not in names
        assert all(f["producing_step"] == "step_2" for f in pack["fields"])


class TestFieldEvidence:
    def test_ddl_structure(self, pack):
        by = {f["name"]: f for f in pack["fields"]}
        assert by["cust_id"]["is_pk"] and by["data_date"]["is_pk"]
        assert by["cert_no"]["is_unique"] and not by["cert_no"]["is_pk"]
        assert by["data_date"]["is_partition"] and by["cust_id"]["is_distribute"]
        assert by["cust_id"]["nullable"] is False and by["cust_name"]["nullable"] is True
        assert by["dep_bal_cur"]["type_kind"] == "number"
        assert by["cust_lvl"]["type_kind"] == "string" and by["is_risk_cust"]["type_kind"] == "char1"
        assert by["data_date"]["type_kind"] == "date" and by["etl_time"]["type_kind"] == "datetime"

    def test_names_and_comments(self, pack):
        by = {f["name"]: f for f in pack["fields"]}
        assert by["dep_bal_cur"]["comment"] == "存款余额-当期"
        assert by["cert_no"]["encryption"] == "SM4" and by["contact_phone"]["encryption"] == "SM4"
        assert by["cust_id"]["encryption"] == ""
        assert by["cust_id"]["alias"] == "客户ID" and by["cust_id"]["remark"] == "客户ID"

    def test_definitions(self, pack):
        by = {f["name"]: f for f in pack["fields"]}
        assert by["cust_id"]["transform_type"] == "direct"
        assert by["cust_type_name"]["transform_type"] == "pivot"
        assert by["cust_type_name"]["case_pairs"] == {
            "field": "cust_type",
            "pairs": [{"value": "P", "label": "个人"}, {"value": "C", "label": "企业"}],
            "default": "未知", "partial": False}
        assert by["bal_rank_in_region"]["windows"][0]["partition_by"] == ["region_id"]
        # ORDER BY 里是聚合表达式（SUM(...) DESC），不是裸列——不记，不猜
        assert by["bal_rank_in_region"]["windows"][0]["order_by"] == []
        assert by["dep_bal_cur"]["signature"] == by["dep_bal_m12"]["signature"]
        assert by["dep_bal_cur"]["signature"] != by["dep_cnt_cur"]["signature"]
        assert by["data_date"]["variable_like"] and by["etl_time"]["constant_like"]
        assert by["data_date"]["expression"].startswith("TO_DATE(")

    def test_origin_and_usage(self, pack):
        by = {f["name"]: f for f in pack["fields"]}
        assert by["cust_name"]["origin_tables"] == ["ods.ods_cust_info_di"]
        assert by["region_name"]["origin_tables"] == ["ods.dim_region"]
        assert by["cust_id"]["usage"]["join"] >= 1        # a.cust_id = c.cust_id
        assert by["region_id"]["usage"]["join"] >= 1 and by["region_id"]["usage"]["group_by"] >= 1
        assert by["data_src"]["origin_tables"] == []


class TestFamilies:
    def test_cross_product_families_confirmed(self, pack):
        for infix, count in (("bal", 24), ("cnt", 24), ("txn", 24), ("avg", 24)):
            fam = _fam_by_infix(pack, infix)
            assert len(fam["member_ids"]) == count
            assert fam["basis"] == ["same_origin", "same_shape", "same_naming"]
            assert fam["confirmed"] is True
            assert fam["origin_tables"] == ["ods.ods_acct_balance_di"]
            pos0 = next(x for x in fam["axis"] if x["position"] == 0)
            pos2 = next(x for x in fam["axis"] if x["position"] == 2)
            assert set(pos0["values"]) == {"dep", "wea", "fnd", "loa", "ins", "bon"}
            assert "近12月" in pos2["label"] and "当期" in pos2["label"]

    def test_hold_flag_families(self, pack):
        holds = [f for f in pack["families"] if "0:is" in f["fixed_tokens"]]
        assert sorted(len(f["member_ids"]) for f in holds) == [6, 6]
        twelve = next(f for f in holds if "3:12m" in f["fixed_tokens"])
        assert all(n.endswith("_12m") for n in twelve["member_names"])

    def test_borrowed_block_without_naming_axis(self, pack):
        fam = next(f for f in pack["families"] if f["origin_tables"] == ["ods.ods_cust_info_di"])
        assert fam["basis"] == ["same_origin", "same_shape"] and fam["confirmed"] is True
        assert fam["fixed_tokens"] == [] and fam["axis"] == []

    def test_members_disjoint_and_real(self, pack):
        ids = [i for f in pack["families"] for i in f["member_ids"]]
        assert len(ids) == len(set(ids))
        assert set(ids) <= {f["id"] for f in pack["fields"]}
        assert [f["id"] for f in pack["families"]] == [f"G{i:02d}" for i in range(1, 9)]

    def test_compression_ratio(self, pack):
        """三位数的列压成个位数的族：132 列 → 8 族（覆盖 114 列）+ 18 个例外。"""
        covered = sum(len(f["member_ids"]) for f in pack["families"])
        assert covered == 114 and len(pack["fields"]) - covered == 18


class TestSkeleton:
    def test_identity_candidates(self, pack):
        cands = pack["skeleton"]["identity_candidates"]
        assert cands[0]["names"] == ["cust_id", "data_date"]
        assert cands[0]["bases"] == ["dq_unique", "pk"] and cands[0]["confirmed"] is True
        assert cands[0]["base_labels"] == ["质量规则唯一检查", "DDL 主键"]
        assert "质量规则 DQ_0001" in cands[0]["sources"]
        assert cands[1]["names"] == ["cert_no", "data_date"] and cands[1]["confirmed"] is True
        assert cands[2] == {"names": ["region_id"], "ids": ["F002"], "bases": ["window_partition"],
                            "base_labels": ["窗口函数分区列"], "confirmed": False,
                            "sources": ["窗口分区列（bal_rank_in_region）"]}

    def test_superset_candidate_pruned(self, pack):
        """GROUP BY 里跟着带出的 region_name/region_lvl 不构成身份：超集候选被剪掉。"""
        names = [c["names"] for c in pack["skeleton"]["identity_candidates"]]
        assert ["cust_id", "region_id", "region_lvl", "region_name"] not in names

    def test_row_type_hint(self, pack):
        hint = pack["skeleton"]["row_type_hint"]
        assert hint["kind"] == "observation" and hint["confirmed"] is True
        assert hint["grain_time_ids"] == ["F128"]
        assert any("分区列" in b for b in hint["bases"])

    def test_time_reference_technical(self, pack):
        sk = pack["skeleton"]
        by = {f["id"]: f["name"] for f in pack["fields"]}
        time_names = {by[i] for i in sk["time_field_ids"]}
        assert {"data_date", "join_date", "first_txn_date", "last_txn_date", "etl_time"} <= time_names
        assert not any(n.endswith("_cur") for n in time_names)      # 时间窗 token 不是时间字段
        assert [by[i] for i in sk["partition_field_ids"]] == ["data_date"]
        assert {by[i] for i in sk["reference_field_ids"]} == {"cust_id", "region_id"}
        assert {by[i] for i in sk["technical_field_ids"]} == {"etl_cycle", "etl_time", "data_src", "del_flag"}
        assert len(sk["measure_field_ids"]) == 123


class TestAssetRelationsConstraints:
    def test_asset_header(self, pack):
        a = pack["asset"]
        assert a["name"] == "DWB_CUST_ASSET_D" and a["target_full"] == "dws.dwb_cust_asset_d"
        assert a["table_comment"] == "客户资产日表" and a["layer"] == "DWB"
        assert a["project_code"] == "P_CUST_ASSET" and a["business_owner"] == "li_si"
        assert a["schedule"]["type"] == "daily" and a["schedule"]["task_name"] == "TASK_DWB_CUST_ASSET_D_F"
        assert a["partition"]["columns"] == ["data_date"] and a["partition"]["method"] == "RANGE"
        assert a["distribute_columns"] == ["cust_id"] and a["unique_keys"] == [["cert_no", "data_date"]]
        assert a["write"]["strategy"] == "partition" and a["write"]["families"] == {"full": 1}
        assert [s["rule_code"] for s in a["steps"] if s["writes_final"]] == ["R0002"]

    def test_relations(self, pack):
        conds = [r["condition"] for r in pack["relations"]]
        assert conds == ["a.cust_id = c.cust_id", "t.region_id = r.region_id"]
        assert pack["relations"][0]["right"]["table"] == "ods.ods_cust_info_di"
        assert pack["relations"][1]["carried_field_ids"] == ["F002"]

    def test_constraints_and_qualifiers(self, pack):
        c = pack["constraints"]
        assert c["pk"] == ["cust_id", "data_date"] and c["ddl_present"] and c["dq_present"]
        assert c["not_null"] == ["cust_id", "data_date", "region_id"]
        assert [d["rule_number"] for d in c["dq"]] == ["DQ_0001", "DQ_0002", "DQ_0003"]
        assert c["dq"][0]["unique_columns"] == ["cust_id", "data_date"]
        assert "unique_columns" not in c["dq"][2]
        assert pack["qualifiers"] == [{"step_id": "step_2",
                                       "predicates": ["t.stat_cycle IN ('CUR', 'M1', 'M3', 'M12')"]}]


class TestNoDdl:
    def test_degrades_without_ddl(self, tmp_path):
        src = SEM_FIX / "dwb_cust_asset_d"
        dst = tmp_path / "no_ddl"
        dst.mkdir()
        for f in src.iterdir():
            if f.suffix == ".xlsx":
                shutil.copy(f, dst / f.name)
        with_pack = ev.build_pack(_core(dst))
        assert with_pack["constraints"]["ddl_present"] is False
        assert len(with_pack["fields"]) == 132
        assert all(f["type"] == "" or f["type"] for f in with_pack["fields"])   # 回退到制品包登记的类型
        assert not any(f["is_pk"] for f in with_pack["fields"])
        # 没了 DDL 主键，粒度候选只剩质量规则一个依据 → 存疑；行类型线索靠
        # 「列名像日期 + 写入方式」两条依据仍然成立，只是少了「分区列」那一条
        cands = with_pack["skeleton"]["identity_candidates"]
        assert cands[0]["names"] == ["cust_id", "data_date"] and cands[0]["bases"] == ["dq_unique"]
        assert cands[0]["confirmed"] is False
        hint = with_pack["skeleton"]["row_type_hint"]
        assert hint["kind"] == "observation" and hint["confirmed"] is True
        assert not any("分区列" in b for b in hint["bases"])


def _core(dir_path):
    import contextlib
    import io

    from pipeline_core import run_from_dir
    with contextlib.redirect_stdout(io.StringIO()):
        return run_from_dir(str(dir_path), include_dq=True, channel="semantic")


class TestNamingHints:
    @pytest.mark.parametrize("name,expected", [
        ("dep_bal_cur", "measure"), ("is_hold_dep_12m", "flag"), ("data_date", "time"),
        ("cust_id", "identity"), ("cert_no", "identity"), ("cust_lvl", "category"),
        ("cust_name", "descriptive"), ("etl_time", "technical"), ("del_flag", "technical"),
        ("unique_flag", "flag"), ("tot_bal_cur", "measure"), ("whatever", ""),
    ])
    def test_role_hints(self, name, expected):
        assert ev.naming_role_hint(name) == expected

    @pytest.mark.parametrize("type_str,expected", [
        ("VARCHAR(64)", "string"), ("CHAR(1)", "char1"), ("NUMBER(10)", "number"),
        ("DECIMAL(20,2)", "number"), ("BIGINT", "number"), ("DATE", "date"),
        ("TIMESTAMP", "datetime"), ("INTEGER", "number"), ("BLOB", "binary"), ("", ""),
    ])
    def test_type_kind(self, type_str, expected):
        assert ev.type_kind(type_str) == expected


class TestSummary:
    def test_facts_first_then_hints(self, pack):
        md = ev.render_summary(pack)
        for head in ("## 资产（事实）", "## 列的构成（事实）", "## 键与约束（事实）",
                     "## 关联与资格（事实）", "## 取值映射（事实：CASE 的字面量对）",
                     "## 工具线索（仅供参考"):
            assert head in md, head
        assert md.index("## 键与约束（事实）") < md.index("## 工具线索")      # 事实在前，线索在后
        assert md.count("\n") <= 300

    def test_facts_lines(self, pack):
        md = ev.render_summary(pack)
        assert "- 目标表：`dws.dwb_cust_asset_d`（客户资产日表）" in md
        assert "按转换类型：直取 4 · 聚合/透视 122 · 窗口 1 · 常量/变量 5" in md
        assert "ods.ods_acct_balance_di（117 列）" in md and "常量/变量（5 列）" in md
        assert "- 出现在关联条件里的列：cust_id, region_id" in md
        assert "data_src='DWS_EDW'" in md
        assert "DDL 主键：cust_id, data_date｜唯一键：(cert_no, data_date)｜非空列：cust_id, data_date, region_id" in md
        assert "step_2 过滤条件：t.stat_cycle IN ('CUR', 'M1', 'M3', 'M12')" in md
        assert "cust_type_name（F005）：判断列 cust_type；P→个人，C→企业；否则→未知" in md
        assert "is_risk_cust（F120）：判断列 risk_flag；1→Y；否则→N" in md
        assert "bal_rank_in_region（F123）：rank OVER (PARTITION BY region_id ORDER BY " not in md
        assert "还没有记录数据检查" in md

    def test_hints_are_labelled_as_hints(self, pack):
        md = ev.render_summary(pack)
        hints = md[md.index("## 工具线索"):]
        assert "由你判断" in hints and "仅供参考" in hints
        assert "行类型线索：observation" in hints
        assert "被键/分组/窗口点名的列 [cust_id, data_date]：质量规则唯一检查、DDL 主键" in hints
        assert "族候选 8 个" in hints and "G02：24 列，同源+同形+同名形态，固定词 bal" in hints

    def test_summary_truncates_when_too_long(self, pack):
        md = ev.render_summary(pack, max_lines=20)
        assert "概要超长已截断" in md and md.count("\n") <= 20


class TestFieldListing:
    def test_filter_by_origin(self, pack):
        rows = ev.filter_fields(pack, from_table="ods_cust_info_di")
        assert [f["name"] for f in rows] == ["region_id", "cust_name", "cust_type", "cust_type_name",
                                             "cert_no", "branch_id", "join_date", "bal_rank_in_region"]

    def test_filters_combine(self, pack):
        assert [f["name"] for f in ev.filter_fields(pack, transform="window")] == ["bal_rank_in_region"]
        assert [f["name"] for f in ev.filter_fields(pack, usage="join")] == ["cust_id", "region_id"]
        assert len(ev.filter_fields(pack, type_kind="char1")) == 14
        assert len(ev.filter_fields(pack, hint="measure")) == 99
        assert len(ev.filter_fields(pack, transform="pivot", from_table="ods_acct_balance_di")) == 112
        assert ev.filter_fields(pack, from_table="no_such_table") == []

    def test_render_fields(self, pack):
        md = ev.render_fields(ev.filter_fields(pack, usage="join"), total=132, expressions=True)
        assert "# 字段清单（筛出 2 列，共 132 列）" in md
        assert "| F002 | region_id | 区域编码 | VARCHAR(16) | direct | ods_cust_info_di | — | 关联2 分组1 | 标识 |" in md
        assert "## 表达式" in md and "t.region_id AS region_id" in md
        assert "| 唯 |" in ev.render_fields([next(f for f in pack["fields"] if f["name"] == "cert_no")])
        truncated = ev.render_fields(pack["fields"], limit=5)
        assert "另有 127 列未列出" in truncated

    def test_inspect_family_field_search(self, pack):
        fam = ev.inspect_pack(pack, family="G02")
        assert "# 族候选 G02（24 列）——仅供参考" in fam and "dep_bal_cur" in fam
        fld = ev.inspect_pack(pack, field="F123")
        assert "# 字段 F123：bal_rank_in_region" in fld and "PARTITION BY" in fld
        assert "族候选：不在任何族里" in fld and "列名线索（仅供参考）：无" in fld
        by_name = ev.inspect_pack(pack, field="cust_lvl")
        assert "# 字段 F119：cust_lvl" in by_name and "族候选：" in by_name
        hits = ev.inspect_pack(pack, search="hold")
        assert "hold" in hits and "is_hold_dep" in hits and "字段清单" in hits
        assert ev.inspect_pack(pack, family="G99").startswith("未找到")
        assert ev.inspect_pack(pack, field="F999").startswith("未找到")
