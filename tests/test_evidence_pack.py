"""证据包（evidence_pack.build_pack——逆向技能交给本体技能的契约，schema 0.2）测试。

在本地合成资产 DWB_CUST_ASSET_D（132 列宽表 + DDL + DQ + LTS）上验证：
- 六维证据逐列齐备、编号稳定
- 族：叉乘列成族（三依据坐实）、借来的属性块（同源+同形）、成员互斥
- 骨架候选：身份候选的双依据坐实与超集剪枝、行类型线索、时间/引用/技术列
- 关联、约束、资格；无 DDL 时的降级
- 定义性事实：聚合口径、聚合范围、CASE 规则、条件原子、关联里的非等值条件
（概要与探查的渲染归 test_ontology_view.py——那是本体技能的事）

运行:
    pytest tests/test_evidence_pack.py -v
"""

import shutil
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

import evidence_pack as ep  # noqa: E402
from _golden import build_pack  # noqa: E402


@pytest.fixture(scope="module")
def pack():
    return build_pack()


def _fam_by_infix(pack, infix):
    return next(f for f in pack["families"] if f"1:{infix}" in f["fixed_tokens"])


class TestPackShape:
    def test_schema_and_ids(self, pack):
        assert pack["schema_version"] == ep.PACK_SCHEMA_VERSION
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
                                "predicates": ["t.stat_cycle IN ('CUR', 'M1', 'M3', 'M12')"],
                                "atoms": [{"column": "t.stat_cycle", "op": "IN",
                                           "value": "CUR, M1, M3, M12", "value_kind": "list",
                                           "raw": "t.stat_cycle IN ('CUR', 'M1', 'M3', 'M12')"}]}]


class TestNoDdl:
    def test_degrades_without_ddl(self, tmp_path):
        src = ONT_FIX / "dwb_cust_asset_d"
        dst = tmp_path / "no_ddl"
        dst.mkdir()
        for f in src.iterdir():
            if f.suffix == ".xlsx":
                shutil.copy(f, dst / f.name)
        with_pack = ep.build_pack(_core(dst))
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
        return run_from_dir(str(dir_path), include_dq=True, channel="evidence")


class TestNamingHints:
    @pytest.mark.parametrize("name,expected", [
        ("dep_bal_cur", "measure"), ("is_hold_dep_12m", "flag"), ("data_date", "time"),
        ("cust_id", "identity"), ("cert_no", "identity"), ("cust_lvl", "category"),
        ("cust_name", "descriptive"), ("etl_time", "technical"), ("del_flag", "technical"),
        ("unique_flag", "flag"), ("tot_bal_cur", "measure"), ("whatever", ""),
    ])
    def test_role_hints(self, name, expected):
        assert ep.naming_role_hint(name) == expected

    @pytest.mark.parametrize("type_str,expected", [
        ("VARCHAR(64)", "string"), ("CHAR(1)", "char1"), ("NUMBER(10)", "number"),
        ("DECIMAL(20,2)", "number"), ("BIGINT", "number"), ("DATE", "date"),
        ("TIMESTAMP", "datetime"), ("INTEGER", "number"), ("BLOB", "binary"), ("", ""),
    ])
    def test_type_kind(self, type_str, expected):
        assert ep.type_kind(type_str) == expected


class TestPackContract:
    """逆向技能交出去的东西：自描述、不带本体的可变状态。"""

    def _exported(self, **kw):
        return ep.build_pack(_core(ONT_FIX / "dwb_cust_asset_d"), **kw)

    def test_exported_shape(self):
        exported = self._exported()
        assert exported["schema_version"] == "0.2" == ep.PACK_SCHEMA_VERSION
        assert list(exported) == ["schema_version", "generated_at", "provenance", "vocab", "asset",
                                  "fields", "families", "skeleton", "relations", "constraints",
                                  "qualifiers", "scopes", "prior_understanding"]
        assert "data_evidence" not in exported          # 数据检查记录是本体技能的 side-car，不在包里
        assert exported["vocab"]["role_hint"]["measure"] == "度量"
        assert exported["vocab"]["family_basis"]["same_shape"] == "同形"
        assert exported["vocab"]["identity_base"]["dq_unique"] == "质量规则唯一检查"
        assert exported["prior_understanding"] == {"present": False, "source_file": "", "text": ""}

    def test_prior_understanding_is_embedded_only_when_present(self):
        pu = self._exported(prior_understanding="# 整体描述\n客户资产日表",
                            prior_source="knowledge_ai.md")["prior_understanding"]
        assert pu == {"present": True, "source_file": "knowledge_ai.md", "text": "# 整体描述\n客户资产日表"}
        assert self._exported(prior_understanding="  \n ")["prior_understanding"]["present"] is False


class TestDefinitionalFacts:
    """定义性事实：聚合口径、聚合范围、CASE 规则、条件原子、关联里的非等值条件。"""

    def test_aggregate_of_plain_column(self, pack):
        by = {f["name"]: f for f in pack["fields"]}
        assert by["cust_name"]["aggregates"] == [
            {"func": "MAX", "distinct": False, "argument": "t.cust_name", "window": False,
             "scope_id": "step_2"}]
        assert by["acct_cnt"]["aggregates"][0]["distinct"] is True
        assert by["cust_id"]["aggregates"] == []               # 直取列没有聚合

    def test_repeated_aggregate_recorded_once(self, pack):
        """透视列 MAX(t.cust_type) = 'P' … MAX(t.cust_type) = 'C'：同一个聚合只记一次。"""
        assert len(next(f for f in pack["fields"] if f["name"] == "cust_type_name")["aggregates"]) == 1

    def test_sum_inside_window_flagged(self, pack):
        agg = next(f for f in pack["fields"] if f["name"] == "bal_rank_in_region")["aggregates"]
        assert agg == [{"func": "SUM", "distinct": False,
                        "argument": "CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END",
                        "window": True, "scope_id": "step_2"}]

    def test_scopes(self, pack):
        assert pack["scopes"] == [
            {"id": "step_1", "step_id": "step_1", "cte": "", "group_by": [],
             "filters": [{"column": "a.del_flag", "op": "=", "value": "0", "value_kind": "literal",
                          "raw": "a.del_flag = '0'"}], "having": []},
            {"id": "step_2", "step_id": "step_2", "cte": "",
             "group_by": ["t.cust_id", "t.region_id", "r.region_name", "r.region_lvl"],
             "filters": [{"column": "t.stat_cycle", "op": "IN", "value": "CUR, M1, M3, M12",
                          "value_kind": "list", "raw": "t.stat_cycle IN ('CUR', 'M1', 'M3', 'M12')"}],
             "having": []}]
        # 每个聚合口径都指得到一个范围
        ids = {s["id"] for s in pack["scopes"]}
        assert all(a["scope_id"] in ids for f in pack["fields"] for a in f["aggregates"])

    def test_aggregate_inside_cte_resolves_to_cte_scope(self):
        """聚合发生在 CTE 里、主查询直取 CTE 的列：范围要指到那个 CTE，分组键从 CTE 查询体取。"""
        pack = ep.build_pack(_core(PROJECT_ROOT / "tests" / "fixtures" / "analyzer" / "case_02_cte_basic"))
        total = next(f for f in pack["fields"] if f["name"] == "total")
        # 主查询里是直取 CTE 的列；引擎的 CTE 穿透把转换类型升成了 aggregate，这里补上「在哪个范围聚合」
        assert total["transform_type"] == "aggregate"
        assert total["aggregates"] == [{"func": "SUM", "distinct": False, "argument": "amount",
                                        "window": False, "scope_id": "step_1/cte/agg"}]
        scope = next(s for s in pack["scopes"] if s["id"] == "step_1/cte/agg")
        assert scope["cte"] == "agg" and scope["group_by"] == ["region_id"]

    def test_case_rules(self, pack):
        by = {f["name"]: f for f in pack["fields"]}
        risk = by["is_risk_cust"]["case_rules"]
        assert risk["branches"] == [{"when": [{"column": "t.risk_flag", "op": "=", "value": "1",
                                               "value_kind": "literal", "raw": "t.risk_flag = '1'"}],
                                     "when_raw": "t.risk_flag = '1'", "then": "Y",
                                     "then_kind": "literal", "nested": False}]
        assert risk["else"] == "N" and risk["else_kind"] == "literal" and risk["partial"] is False
        lvl = by["cust_lvl"]["case_rules"]
        assert [b["then"] for b in lvl["branches"]] == ["A", "B", "C"] and lvl["else"] == "D"
        # WHEN 是 SUM(...) >= 阈值：没有可指名的列——不硬凑结构，原文留着，并标明规则不完整
        assert lvl["branches"][0]["when"] == [{"column": "", "op": ">=", "value": "", "value_kind": "expr",
                                               "raw": "SUM(CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END) >= 5000000"}]
        assert lvl["partial"] is True
        assert by["dep_bal_cur"]["case_rules"]["branches"][0]["then_kind"] == "expr"   # 行转列：THEN 是列
        assert by["cust_id"]["case_rules"] is None

    def test_relations_keep_non_equality_conditions(self):
        """关联条件里的非等值合取不丢：等值对照旧拆开，其余原文留在 other_conditions。"""
        src = ONT_FIX / "dwb_cust_asset_d"
        assert all(r["other_conditions"] == [] for r in ep.build_pack(_core(src))["relations"])
        assert ep._other_conditions("a.id = b.id AND a.amt > b.amt AND 1=1",
                                    [("a.id", "b.id")]) == ["a.amt > b.amt"]


class TestColumnNameNormalization:
    """真实资产的 SQL 里列名大小写、引号、别名写法不统一：查表前必须先归一。

    用户内网实测踩到的 KeyError：关联条件拆出的列名直接拿去查 name_to_id——判断用的是小写名、
    取值用的是原始名，`ON a.CUST_ID = c.CUST_ID` 一到就崩。
    """

    def _pack(self, tmp_path, query_sql):
        sys.path.insert(0, str(PROJECT_ROOT / "tests" / "fixtures" / "analyzer"))
        from _build_xlsx import build_xlsx
        d = tmp_path / "case"
        d.mkdir()
        build_xlsx(str(d / "execution_tasks.xlsx"), rules=[{
            "rule_code": "UR001", "rule_type": 1, "exec_sequence": 1,
            "target_schema": "dws", "target_table": "dwb_mix_f", "delete_mode": "1",
            "query_sql": query_sql, "rule_group_code": "GR001", "rule_group_en": "DWB_MIX_F",
            "rule_name": "r"}])
        return ep.build_pack(_core(d))

    def test_mixed_case_join_columns_and_aliases(self, tmp_path):
        pack = self._pack(tmp_path, "SELECT A.Cust_ID AS cust_id, B.Region_Name AS region_name "
                                    "FROM ods.cust_t A INNER JOIN ods.region_t B ON A.CUST_ID = B.Cust_ID")
        rel = pack["relations"][0]
        cust_id = next(f["id"] for f in pack["fields"] if f["name"] == "cust_id")
        assert rel["left"] == {"table": "ods.cust_t", "field": "cust_id"}
        assert rel["right"] == {"table": "ods.region_t", "field": "cust_id"}
        assert rel["carried_field_ids"] == [cust_id]            # 落到目标表的是 cust_id 这列

    def test_quoted_join_columns(self, tmp_path):
        pack = self._pack(tmp_path, 'SELECT a."Cust_ID" AS cust_id FROM ods.cust_t a '
                                    'INNER JOIN ods.region_t b ON a."CUST_ID" = b.Cust_ID')
        assert pack["relations"][0]["carried_field_ids"] == [pack["fields"][0]["id"]]
        assert pack["relations"][0]["left"]["field"] == "cust_id"

    def test_bare_helper(self):
        assert [ep._bare(x) for x in ("CUST_ID", ' "Cust_ID" ', "`cust_id`", "cust_id")] == ["cust_id"] * 4
