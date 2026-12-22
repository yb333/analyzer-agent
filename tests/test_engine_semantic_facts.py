"""引擎往知识草稿里补的四样确定性事实——任务层只消费、不再自己解析 SQL 的前提。

- data_flow.steps[].relations       全范围关联：主查询 / CTE / 子查询 / UNION 分支 + WHERE 里的 (+)
- fields[].lineage_kind/defined_at  全链路标记：直取 / 加工 / 常量 / 未知，加工发生在哪一步
- fields[].signature                表达式结构签名：解析时由语法树直接算，与文本版一致
- data_flow.tables[].ddl            DDL 声明的表结构（没有 DDL 的表不挂）

纪律：只增不改。joins[] 一个元素都不许动（四视图、facts、SPEC 按位置读它）。

运行:
    pytest tests/test_engine_semantic_facts.py -v
"""

import contextlib
import glob
import io
import json
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANALYZER_REF = PROJECT_ROOT / "dws-pipeline-analyzer" / "references"
sys.path.insert(0, str(ANALYZER_REF))
sys.path.insert(0, str(PROJECT_ROOT / "tests" / "fixtures" / "analyzer"))

import sqlglot  # noqa: E402

import engine  # noqa: E402
from _build_xlsx import build_xlsx  # noqa: E402
from pipeline_core import run_from_dir  # noqa: E402

ONT_FIX = PROJECT_ROOT / "tests" / "fixtures" / "ontology" / "dwb_cust_asset_d"


def _rel(sql: str) -> list:
    return engine._collect_relations(sqlglot.parse_one(sql, read="oracle"))


def _knowledge(rules: list, ddl: str = "") -> dict:
    """造一个最小的制品目录跑引擎（可带一份 DDL），返回知识草稿。"""
    d = Path(tempfile.mkdtemp(prefix="sem_facts_"))
    build_xlsx(str(d / "execution_tasks.xlsx"), rules=rules)
    if ddl:
        (d / "t.sql").write_text(ddl, encoding="utf-8")
    with contextlib.redirect_stdout(io.StringIO()):
        return run_from_dir(str(d), include_dq=True, channel="evidence")["knowledge"]


def _rule(sql: str, table: str, code: str = "UR001", seq: int = 1, delete_mode: str = "1") -> dict:
    return {"rule_code": code, "rule_type": 1, "exec_sequence": seq, "target_schema": "dws",
            "target_table": table, "delete_mode": delete_mode, "query_sql": sql,
            "rule_group_code": "GR001", "rule_group_en": "DWB_FACT_F", "rule_name": "r"}


def _final_fields(k: dict, table: str) -> dict:
    final = next(s for s in k["topology"]["steps"] if s["target_table_full"] == table)
    return {f["target_field"]: f for f in k["field_mappings"]["fields"]
            if f["producing_step"] == final["step_id"]}


@pytest.fixture(scope="module")
def ont():
    d = Path(tempfile.mkdtemp(prefix="sem_facts_ont_"))
    shutil.copytree(ONT_FIX, d / "x")
    with contextlib.redirect_stdout(io.StringIO()):
        return run_from_dir(str(d / "x"), include_dq=True, channel="evidence")["knowledge"]


class TestRelationsAllScopes:
    def test_main_scope_names_are_normalized(self):
        """列名大小写、引号、别名大小写都不影响：解析时就归一（用户实测的 KeyError 从根上解决）。"""
        rel = _rel('SELECT A.Cust_ID AS cust_id, B.Region_Name AS region_name '
                   'FROM ods.cust_t A INNER JOIN ods.region_t B ON A."CUST_ID" = B.Cust_ID')
        assert rel == [{"scope": "main", "join_type": "INNER JOIN",
                        "left": {"table": "ods.cust_t", "alias": "a", "column": "cust_id"},
                        "right": {"table": "ods.region_t", "alias": "b", "column": "cust_id"},
                        "other_conditions": [], "condition": 'A."CUST_ID" = B.Cust_ID'}]

    def test_cte_subquery_non_equality(self):
        sql = ('WITH base AS (SELECT cust_id, SUM(amt) AS total FROM ods.tx x GROUP BY cust_id), '
               'agg2 AS (SELECT b.cust_id, b.total FROM base b JOIN ods.dim c ON B.CUST_ID = c."Cust_ID") '
               'SELECT s.cust_id, s.total, d.region_name FROM (SELECT a.cust_id, a.total FROM agg2 a) s '
               "LEFT JOIN ods.region d ON s.REGION_ID = d.region_id AND d.flag = 'Y'")
        rel = _rel(sql)
        assert [(r["scope"], r["join_type"], r["right"]["table"]) for r in rel] == [
            ("main", "LEFT JOIN", "ods.region"), ("cte:agg2", "INNER JOIN", "ods.dim")]
        # 子查询来源：表记成 (subquery:别名)；等值之外的合取留在 other_conditions
        assert rel[0]["left"] == {"table": "(subquery:s)", "alias": "s", "column": "region_id"}
        assert rel[0]["other_conditions"] == ["d.flag = 'Y'"]
        # 引用 CTE：表记 CTE 名
        assert rel[1]["left"] == {"table": "base", "alias": "b", "column": "cust_id"}

    def test_oracle_outer_join_mark_and_union_branches(self):
        sql = ("SELECT a.id, b.name FROM ods.a a, ods.b b WHERE a.id = b.id(+) AND a.del_flag = '0' "
               "UNION ALL SELECT c.id, d.name FROM ods.c c JOIN ods.d d ON c.id = d.id")
        rel = _rel(sql)
        assert [(r["scope"], r["join_type"]) for r in rel] == [
            ("main/branch1", "LEFT JOIN"), ("main/branch2", "INNER JOIN")]
        assert rel[0]["right"]["table"] == "ods.b"        # 带 (+) 的一侧是被关联侧
        assert "a.del_flag" not in json.dumps(rel)         # 普通过滤条件不是关联

    def test_condition_without_equality_keeps_raw(self):
        rel = _rel("SELECT a.x FROM t a JOIN u b ON a.amt > b.amt OR a.k = b.k")
        assert rel == [{"scope": "main", "join_type": "INNER JOIN", "left": {}, "right": {},
                        "other_conditions": ["a.amt > b.amt OR a.k = b.k"],
                        "condition": "a.amt > b.amt OR a.k = b.k"}]

    def test_scalar_subquery_in_where_is_not_a_scope(self):
        rel = _rel("SELECT a.x FROM t a WHERE a.id IN (SELECT id FROM ods.u)")
        assert rel == []

    def test_comes_through_parse_single_sql(self):
        parsed = engine.parse_single_sql(
            "SELECT a.id FROM ods.t a JOIN ods.u b ON a.id = b.id", "oracle")
        assert parsed.relations[0]["right"]["table"] == "ods.u"
        assert parsed.parse_error == ""

    def test_step_dict_has_relations_and_joins_untouched(self):
        k = _knowledge([_rule("SELECT a.cust_id, b.region_name FROM ods.cust_t a "
                              "JOIN ods.region_t b ON a.cust_id = b.cust_id", "dwb_f")])
        step = k["data_flow"]["steps"][0]
        assert step["relations"][0]["left"]["table"] == "ods.cust_t"
        # joins 的元素形状与以前完全一样——relations 是兄弟键，不往里追加
        assert [sorted(j) for j in step["joins"]] == [
            ["alias", "join_condition", "join_type", "source_table"]] * 2

    def test_every_step_carries_the_relations_key(self, ont):
        """每一步都落 relations 键（结构字典的锁要求键存在，空列表可以）。"""
        assert ont["data_flow"]["steps"]
        for step in ont["data_flow"]["steps"]:
            assert isinstance(step["relations"], list)


class TestLineageKind:
    def test_kinds_on_the_ontology_fixture(self, ont):
        by = _final_fields(ont, "dws.dwb_cust_asset_d")
        assert by["cust_id"]["lineage_kind"] == "pass_through"       # 全链路直取
        assert by["region_name"]["lineage_kind"] == "pass_through"
        assert by["cust_name"]["lineage_kind"] == "derived" and by["cust_name"]["defined_at"] == "step_2"
        assert by["dep_bal_cur"]["lineage_kind"] == "derived"
        assert by["data_date"]["lineage_kind"] == "constant"
        assert by["etl_time"]["lineage_kind"] == "constant"

    def test_every_field_carries_both_keys(self, ont):
        for f in ont["field_mappings"]["fields"]:
            assert f["lineage_kind"] in ("pass_through", "derived", "constant", "unknown"), f["target_field"]
            assert isinstance(f["defined_at"], str), f["target_field"]

    def test_derived_in_an_earlier_step_points_there(self):
        """本步直取、上游加工的列：定义步骤指向上游那一步。"""
        k = _knowledge([
            _rule("SELECT cust_id, SUM(amt) AS tot FROM ods.tx GROUP BY cust_id", "dws.tmp1_f", "UR001", 1),
            _rule("SELECT t.cust_id, t.tot FROM dws.tmp1_f t", "dwb_f", "UR002", 2),
        ])
        by = _final_fields(k, "dws.dwb_f")
        assert by["cust_id"]["lineage_kind"] == "pass_through"
        assert by["tot"]["lineage_kind"] == "derived" and by["tot"]["defined_at"] == "step_1"

    def test_transform_type_is_not_mutated(self):
        k = _knowledge([_rule("SELECT a.cust_id, MAX(a.name) AS name FROM ods.t a GROUP BY a.cust_id",
                              "dwb_f")])
        by = _final_fields(k, "dws.dwb_f")
        assert by["name"]["transform_type"] == "aggregate" and by["name"]["lineage_kind"] == "derived"


class TestSignature:
    def test_every_field_matches_the_text_api(self):
        """解析时算的签名必须与 expression_signature(文本) 逐个一致（文本版有独立测试锁着）。"""
        checked, bad = 0, []
        for xlsx in sorted(glob.glob(str(PROJECT_ROOT / "tests" / "fixtures" / "**" / "execution_tasks.xlsx"),
                                     recursive=True)):
            dst = Path(tempfile.mkdtemp(prefix="sem_sig_"))
            shutil.copytree(Path(xlsx).parent, dst / Path(xlsx).parent.name)
            with contextlib.redirect_stdout(io.StringIO()):
                k = run_from_dir(str(dst / Path(xlsx).parent.name), include_dq=True, channel="evidence")["knowledge"]
            for f in k["field_mappings"]["fields"]:
                hops = f.get("lineage") or []
                if not hops or f["lineage_kind"] == "unknown":
                    continue
                checked += 1
                if f["signature"] != engine.expression_signature(hops[0]["raw_sql"]):
                    bad.append((Path(xlsx).parent.name, f["target_field"]))
        assert checked > 200 and bad == []


class TestDdlStructure:
    def test_target_and_source_tables_carry_what_ddl_declares(self, ont):
        tables = {(t["schema"], t["name"]): t for t in ont["data_flow"]["tables"]}
        target = tables[("dws", "dwb_cust_asset_d")]["ddl"]
        assert target["comment"] == "客户资产日表"
        assert target["partition_columns"] == ["data_date"] and target["partition_method"] == "RANGE"
        assert target["distribute_columns"] == ["cust_id"]
        assert target["unique_keys"] == [["cert_no", "data_date"]]
        assert target["fields"]["cust_id"] == {
            "type": "VARCHAR(64)", "comment": "客户ID", "nullable": False, "default_value": "",
            "is_pk": True, "is_unique": False, "is_distribute_key": True}
        # 源表的 DDL 也挂（借来的属性要能查上游的类型和注释）
        assert tables[("ods", "ods_cust_info_di")]["ddl"]["comment"] == "客户基本信息表"
        assert "is_pk" not in tables[("ods", "dim_region")]["ddl"]["fields"]["region_name"] or \
            tables[("ods", "dim_region")]["ddl"]["fields"]["region_name"]["is_pk"] is False

    def test_table_without_ddl_has_no_key(self, ont):
        tmp = next(t for t in ont["data_flow"]["tables"] if t["name"] == "tmp_cust_asset_detail")
        assert "ddl" not in tmp

    def test_nothing_attached_without_ddl(self):
        k = _knowledge([_rule("SELECT a.x FROM ods.t a", "dwb_f")])
        assert all("ddl" not in t for t in k["data_flow"]["tables"])
