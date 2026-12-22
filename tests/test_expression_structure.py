"""表达式结构提取（engine.extract_* / expression_signature）。

三个纯 AST 函数是语义证据包的原料：
- extract_case_literal_pairs：CASE WHEN 的「条件取值 → 结果取值」对（枚举的声明形态）
- extract_window_partition：窗口函数的分区列/排序列（去重键、取最新的判据）
- expression_signature：表达式结构签名（「同形」判族依据）

v1.35 起另有四个「定义性事实」提取函数（聚合口径 / 分组键 / 条件原子 / CASE 规则）：
- extract_aggregates：聚合函数、去重标志、参数、是否窗口聚合
- extract_group_keys：一条 SELECT 的顶层分组键（主查询与 CTE 查询体都能用）
- extract_predicate_atoms：WHERE 条件的原子结构（列 / 运算 / 值 / 值类型）
- extract_case_rules：CASE 的规则形态（阈值、AND 复合条件都记，认不出保留原文）

运行:
    pytest tests/test_expression_structure.py -v
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANALYZER_REF = PROJECT_ROOT / "dws-pipeline-analyzer" / "references"
sys.path.insert(0, str(ANALYZER_REF))

from engine import (extract_aggregates, extract_case_literal_pairs,  # noqa: E402
                    extract_case_rules, extract_group_keys,
                    extract_predicate_atoms, extract_window_partition,
                    expression_signature)


class TestCaseLiteralPairs:
    def test_eq_and_in_with_else(self):
        out = extract_case_literal_pairs(
            "CASE WHEN status = '1' THEN '正常' WHEN status IN ('2', '3') THEN '冻结' "
            "ELSE '未知' END AS cust_status")
        assert out == {
            "field": "status",
            "pairs": [{"value": "1", "label": "正常"},
                      {"value": "2", "label": "冻结"},
                      {"value": "3", "label": "冻结"}],
            "default": "未知",
            "partial": False,
        }

    def test_trailing_alias_stripped_and_field_lowered(self):
        out = extract_case_literal_pairs("CASE WHEN t.Status = 'A' THEN 1 END AS x")
        assert out["field"] == "status"
        assert out["pairs"] == [{"value": "A", "label": "1"}]

    def test_literal_on_left_side(self):
        out = extract_case_literal_pairs("CASE WHEN 'Y' = flag THEN '是' ELSE '否' END")
        assert out["field"] == "flag"
        assert out["pairs"] == [{"value": "Y", "label": "是"}]

    def test_missing_else_marks_partial(self):
        """没有 ELSE：未列出的取值落 NULL——partial=True。"""
        out = extract_case_literal_pairs("CASE WHEN f = '1' THEN 'A' END")
        assert out["partial"] is True and out["default"] == ""

    def test_nonliteral_result_marks_partial(self):
        """THEN 是列而不是字面量：认出的照给，整体标 partial。"""
        out = extract_case_literal_pairs("CASE WHEN f = '1' THEN 'A' WHEN f = '2' THEN g.h END")
        assert out["pairs"] == [{"value": "1", "label": "A"}]
        assert out["partial"] is True

    def test_threshold_case_not_an_enum(self):
        """按阈值分支（amt > 100）不是码值映射——认不出就返回空，不硬凑。"""
        assert extract_case_literal_pairs(
            "CASE WHEN amt > 100 THEN 'A' WHEN amt > 50 THEN 'B' ELSE 'C' END") == {}

    def test_no_case_or_unparsable(self):
        assert extract_case_literal_pairs("t.cust_id") == {}
        assert extract_case_literal_pairs("") == {}
        assert extract_case_literal_pairs("CASE WHEN") == {}

    def test_nested_case_pairs_merged(self):
        out = extract_case_literal_pairs(
            "CASE WHEN a = 'X' THEN CASE WHEN b = '1' THEN 'P' ELSE 'Q' END ELSE 'Z' END")
        values = {(p["value"], p["label"]) for p in out["pairs"]}
        assert ("1", "P") in values and ("X", "Z") not in values  # 外层结果是子 CASE，非字面量
        assert out["partial"] is True


class TestWindowPartition:
    def test_row_number_dedupe(self):
        out = extract_window_partition(
            "ROW_NUMBER() OVER (PARTITION BY cust_id, acct_id ORDER BY ETL_DATE DESC) AS rn")
        assert out == [{"func": "row_number", "partition_by": ["cust_id", "acct_id"],
                        "order_by": ["etl_date"], "order_desc": [True]}]

    def test_sum_over_without_partition(self):
        out = extract_window_partition("SUM(x) OVER (ORDER BY t)")
        assert out[0]["partition_by"] == [] and out[0]["order_by"] == ["t"]
        assert out[0]["order_desc"] == [False]

    def test_no_window(self):
        assert extract_window_partition("SUM(a.b)") == []
        assert extract_window_partition("") == []

    def test_expression_partition_component_skipped(self):
        """PARTITION BY TRUNC(dt)：不是裸列的成分不记。"""
        out = extract_window_partition("COUNT(1) OVER (PARTITION BY TRUNC(dt))")
        assert out[0]["partition_by"] == []


class TestExpressionSignature:
    def test_same_template_different_params(self):
        a = expression_signature("SUM(CASE WHEN m1_bal > 0 THEN 1 ELSE 0 END) AS m1_cnt")
        b = expression_signature("SUM(CASE WHEN m3_bal > 0 THEN 1 ELSE 0 END) AS m3_cnt")
        assert a and a == b

    def test_different_operators_differ(self):
        assert expression_signature("COUNT(DISTINCT a)") != expression_signature("SUM(a)")
        assert expression_signature("a + b") != expression_signature("a - b")

    def test_string_vs_number_literal(self):
        assert expression_signature("NVL(a, 'x')") != expression_signature("NVL(a, 0)")

    def test_order_direction_kept(self):
        asc = expression_signature("ROW_NUMBER() OVER (ORDER BY d)")
        desc = expression_signature("ROW_NUMBER() OVER (ORDER BY d DESC)")
        assert asc != desc

    def test_table_alias_ignored(self):
        assert expression_signature("t1.x") == expression_signature("t2.y")
        assert expression_signature("t1.x") == "col"

    def test_unparsable_returns_empty(self):
        assert expression_signature("SELECT FROM WHERE") == ""
        assert expression_signature("") == ""


class TestAggregates:
    def test_simple_sum_with_alias(self):
        out = extract_aggregates("SUM(t.bal) AS dep_bal")
        assert out == [{"func": "SUM", "distinct": False, "argument": "t.bal", "window": False}]

    def test_count_distinct_and_star(self):
        assert extract_aggregates("COUNT(DISTINCT a, b)")[0] == {
            "func": "COUNT", "distinct": True, "argument": "a, b", "window": False}
        assert extract_aggregates("COUNT(*)")[0]["argument"] == "*"

    def test_argument_kept_as_expression(self):
        out = extract_aggregates("MAX(CASE WHEN t.status = '1' THEN 1 ELSE 0 END)")
        assert out[0]["func"] == "MAX"
        assert out[0]["argument"] == "CASE WHEN t.status = '1' THEN 1 ELSE 0 END"

    def test_window_aggregate_flagged(self):
        """SUM(x) OVER (...)：口径是组内累计而不是全组合计——要能区分。"""
        out = extract_aggregates("SUM(x) OVER (PARTITION BY cust_id ORDER BY d)")
        assert out[0]["window"] is True and out[0]["func"] == "SUM"

    def test_ranking_functions_are_not_aggregates(self):
        """RANK/DENSE_RANK/NTILE 是排序不是聚合（sqlglot 把它们也归为聚合函数）。"""
        assert extract_aggregates("ROW_NUMBER() OVER (ORDER BY d)") == []
        assert extract_aggregates("RANK() OVER (PARTITION BY r ORDER BY SUM(x) DESC)") == [
            {"func": "SUM", "distinct": False, "argument": "x", "window": True}]
        assert extract_aggregates("NTILE(4) OVER (ORDER BY x)") == []

    def test_none_or_unparsable(self):
        assert extract_aggregates("ABS(x) + NVL(y, 0)") == []
        assert extract_aggregates("") == []


class TestGroupKeys:
    def test_main_query_keys_in_order(self):
        """整条语句：DWS 专有子句、占位符、行尾分号都不妨碍。"""
        sql = ("SELECT cust_id, region_id, SUM(bal) AS bal FROM ods.t "
               "WHERE data_date = ${bizdate} GROUP BY cust_id, region_id "
               "DISTRIBUTE BY HASH(cust_id);")
        assert extract_group_keys(sql) == ["cust_id", "region_id"]

    def test_cte_body(self):
        body = "SELECT cust_id, SUM(bal) AS bal FROM ods.t WHERE d = ${bizdate} GROUP BY cust_id"
        assert extract_group_keys(body) == ["cust_id"]

    def test_union_has_no_single_grain(self):
        """集合操作没有统一的顶层分组——返回空，不猜。"""
        assert extract_group_keys(
            "SELECT a FROM x GROUP BY a UNION ALL SELECT a FROM y GROUP BY a") == []

    def test_no_group_or_unparsable(self):
        assert extract_group_keys("SELECT a FROM x") == []
        assert extract_group_keys("SELECT FROM WHERE") == []
        assert extract_group_keys("") == []


class TestPredicateAtoms:
    def test_full_shape(self):
        out = extract_predicate_atoms(
            "WHERE 1=1 AND a.del_flag = 'N' AND data_date >= ${bizdate} AND t.id = b.id(+) "
            "AND amt > 100 AND status IN ('1', '2') AND x IS NOT NULL AND n BETWEEN 1 AND 10")
        assert out == [
            {"column": "a.del_flag", "op": "=", "value": "N", "value_kind": "literal",
             "raw": "a.del_flag = 'N'"},
            {"column": "data_date", "op": ">=", "value": "${bizdate}", "value_kind": "parameter",
             "raw": "data_date >= '${bizdate}'"},
            {"column": "t.id", "op": "=", "value": "b.id", "value_kind": "column", "raw": "t.id = b.id"},
            {"column": "amt", "op": ">", "value": "100", "value_kind": "literal", "raw": "amt > 100"},
            {"column": "status", "op": "IN", "value": "1, 2", "value_kind": "list",
             "raw": "status IN ('1', '2')"},
            {"column": "x", "op": "IS NOT NULL", "value": "", "value_kind": "null",
             "raw": "NOT x IS NULL"},
            {"column": "n", "op": "BETWEEN", "value": "1 AND 10", "value_kind": "range",
             "raw": "n BETWEEN 1 AND 10"},
        ]

    def test_literal_on_left_is_normalized(self):
        out = extract_predicate_atoms("'Y' = flag")
        assert out[0]["column"] == "flag" and out[0]["value"] == "Y"

    def test_negated_comparison(self):
        assert extract_predicate_atoms("NOT (flag = 'Y')")[0]["op"] == "<>"

    def test_function_of_single_column_is_structured(self):
        """列外包一层函数（透视里的 MAX(t.status)、SUBSTR(x,1,2)）：按列处理并记下外包函数。"""
        out = extract_predicate_atoms("SUBSTR(x, 1, 2) = 'ab' AND MAX(t.status) = '1'")
        assert [(a["column"], a["wrapped"], a["op"], a["value"]) for a in out] == [
            ("x", "SUBSTR", "=", "ab"), ("t.status", "MAX", "=", "1")]
        assert "wrapped" not in extract_predicate_atoms("a = 1")[0]      # 裸列不带这个键

    def test_unrecognized_keeps_raw(self):
        """OR 组、EXISTS：没有可指名的列，但原文不丢。"""
        out = extract_predicate_atoms("(a = 1 OR b = 2) AND EXISTS (SELECT 1 FROM t WHERE t.id = a.id)")
        assert [a["value_kind"] for a in out] == ["other", "subquery"]
        assert out[0]["raw"] == "(a = 1 OR b = 2)" and out[0]["column"] == ""
        assert out[1]["op"] == "EXISTS" and out[1]["value"].startswith("SELECT 1 FROM t")

    def test_unparsable_falls_back_to_text_atoms(self):
        out = extract_predicate_atoms("WHERE a.x = )) AND b.y = 1")
        assert [a["value_kind"] for a in out] == ["other", "other"]
        assert out[1]["raw"] == "b.y = 1"

    def test_empty(self):
        assert extract_predicate_atoms("") == []
        assert extract_predicate_atoms("WHERE 1=1") == []


class TestCaseRules:
    def test_threshold_and_compound_conditions(self):
        """阈值分支、AND 复合条件都是规则；literal_pairs 对它是认不出的。"""
        out = extract_case_rules(
            "CASE WHEN amt > 100 THEN 'A' WHEN amt > 50 AND flag = '1' THEN 'B' ELSE 'C' END AS lvl")
        assert out["else"] == "C" and out["else_kind"] == "literal" and out["partial"] is False
        b1, b2 = out["branches"]
        assert [(a["column"], a["op"], a["value"]) for a in b1["when"]] == [("amt", ">", "100")]
        assert [(a["column"], a["op"], a["value"]) for a in b2["when"]] == [
            ("amt", ">", "50"), ("flag", "=", "1")]
        assert b1["then"] == "A" and b2["then"] == "B"
        assert extract_case_literal_pairs(
            "CASE WHEN amt > 100 THEN 'A' WHEN amt > 50 THEN 'B' ELSE 'C' END") == {}

    def test_simple_case_folded_to_equality(self):
        out = extract_case_rules("CASE status WHEN '1' THEN '正常' WHEN '2' THEN '冻结' END")
        assert [(b["when"][0]["column"], b["when"][0]["value"], b["then"]) for b in out["branches"]] == [
            ("status", "1", "正常"), ("status", "2", "冻结")]
        assert out["else_kind"] == "none" and out["partial"] is True     # 没有 ELSE

    def test_nested_case_in_then(self):
        out = extract_case_rules(
            "CASE WHEN a = 1 THEN CASE WHEN b = 2 THEN 'x' ELSE 'y' END ELSE 'z' END")
        assert len(out["branches"]) == 1                       # 内层 CASE 不单独成规则
        assert out["branches"][0]["nested"] is True and out["branches"][0]["then_kind"] == "expr"
        assert out["else"] == "z" and out["partial"] is True

    def test_or_group_marks_partial_but_keeps_raw(self):
        out = extract_case_rules("CASE WHEN a > 1 AND (f = 'x' OR f = 'y') THEN 1 ELSE 0 END")
        atoms = out["branches"][0]["when"]
        assert atoms[1]["value_kind"] == "other" and atoms[1]["raw"] == "(f = 'x' OR f = 'y')"
        assert out["partial"] is True

    def test_column_then_is_expression(self):
        """透视列 MAX(CASE WHEN prod = 'dep' THEN bal END)：THEN 是列，记表达式。"""
        out = extract_case_rules("MAX(CASE WHEN prod = 'dep' THEN bal END)")
        b = out["branches"][0]
        assert b["then"] == "bal" and b["then_kind"] == "expr" and b["nested"] is False

    def test_wrapped_column_in_when(self):
        """透视里常见的 MAX(t.status) = '1'：判断列是 t.status，外包 MAX；规则完整。"""
        out = extract_case_rules("CASE WHEN MAX(t.cust_type) = 'P' THEN '个人' ELSE '其他' END")
        assert out["partial"] is False
        assert out["branches"][0]["when"] == [
            {"column": "t.cust_type", "op": "=", "value": "P", "value_kind": "literal",
             "wrapped": "MAX", "raw": "MAX(t.cust_type) = 'P'"}]     # raw 是条件原文，column 已剥掉外包函数

    def test_no_case_or_unparsable(self):
        assert extract_case_rules("ABS(x)") == {}
        assert extract_case_rules("CASE WHEN )) THEN") == {}
        assert extract_case_rules("") == {}
