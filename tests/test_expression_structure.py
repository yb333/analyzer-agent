"""表达式结构签名（engine.expression_signature）。

签名是引擎往知识草稿补的确定性事实之一（fields[].signature，解析时由语法树直接算）：
列名与字面量占位化，只留算子与函数骨架——语义侧拿它聚"同形"的列。
引擎只做追和拼、不翻译 SQL：v1.35 为证据包加的 extract_* 拆解函数已随证据包一起删除（v1.36）。

运行:
    pytest tests/test_expression_structure.py -v
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANALYZER_REF = PROJECT_ROOT / "dws-pipeline-analyzer" / "references"
sys.path.insert(0, str(ANALYZER_REF))

from engine import expression_signature  # noqa: E402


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
