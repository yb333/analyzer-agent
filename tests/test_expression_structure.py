"""表达式结构提取（engine.extract_* / expression_signature）。

三个纯 AST 函数是语义证据包的原料：
- extract_case_literal_pairs：CASE WHEN 的「条件取值 → 结果取值」对（枚举的声明形态）
- extract_window_partition：窗口函数的分区列/排序列（去重键、取最新的判据）
- expression_signature：表达式结构签名（「同形」判族依据）

运行:
    pytest tests/test_expression_structure.py -v
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANALYZER_REF = PROJECT_ROOT / "dws-pipeline-analyzer" / "references"
sys.path.insert(0, str(ANALYZER_REF))

from engine import (extract_case_literal_pairs, extract_window_partition,  # noqa: E402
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
