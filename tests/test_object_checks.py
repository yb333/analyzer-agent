"""对象级的数据检查（object_checks，对象本体技能 dws-object-ontology）测试。

与资产级是同一套办法：模型写 SQL、写一句主张，工具按结果算真假。这里锁住：
    与资产级同源   结果解析、主张求值、日志读写的代码是从资产级原样拷贝的——两份必须逐字一致（守卫）
    关联列画像     每张表每个关联列（同名列 + 粒度键）的行数、去重数、空值数；只带各表的必带条件；只读
    记账           检查按记录顺序编号 O001…；坏记录隔离，不影响其余；画像并成一行一条
    报告           画像表 + 检查记录 + 判不了的记录
运行:
    pytest tests/test_object_checks.py -v
"""

import ast
import sys

import pytest

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "dws-asset-ontology" / "references"))

import object_checks as oc  # noqa: E402
import object_view as ov  # noqa: E402
import ontology_checks as ovc  # noqa: E402  # 只在测试里对照，技能之间不 import
sys.path.insert(0, str(PROJECT_ROOT / "tests" / "fixtures" / "ontology"))
import _sync_shared  # noqa: E402

SHARED = _sync_shared.SHARED          # 与同步脚本同一份清单：改了资产级的同源定义，先跑 _sync_shared.py


@pytest.fixture(scope="module")
def facts(opp_dir, tmp_path_factory):
    return ov.build_facts(ov.load_assets(tmp_path_factory.mktemp("obj"), dirs=[opp_dir / a for a in (
        "DIM_CUSTOMER", "DWB_OPP_APPROVAL_D", "DWB_OPP_FCST_M", "DWB_OPP_INFO_D", "DWB_OPP_PLAN_D")]))


def _top_level_defs(path) -> dict:
    """模块里每个顶层定义（函数 / 类 / 赋值）的源码原文，按名字取。常量没有源码对象，所以按语法树的行区间切。"""
    text = Path(path).read_text(encoding="utf-8")
    lines = text.split("\n")
    out = {}
    for node in ast.parse(text).body:
        names = []
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names = [node.name]
        elif isinstance(node, ast.Assign):
            names = [t.id for t in node.targets if isinstance(t, ast.Name)]
        for n in names:
            out[n] = "\n".join(lines[node.lineno - 1:node.end_lineno])
    return out


class TestSharedWithTheAssetSkill:
    def test_the_copied_part_is_byte_identical_to_the_asset_skill(self):
        """两个技能独立安装、互不 import，主张的写法却只能有一套：同源区间逐字一致，改一处必须两边一起改。"""
        theirs, mine = _top_level_defs(ovc.__file__), _top_level_defs(oc.__file__)
        assert [mine[n] for n in SHARED] == [theirs[n] for n in SHARED]
        assert _sync_shared.object_block(Path(oc.__file__).read_text(encoding="utf-8")) == _sync_shared.shared_block(theirs), \
            "对象级的同源区间和资产级不一致：改了资产级就跑 python3 tests/fixtures/ontology/_sync_shared.py"
        assert "【与资产级同源】" in (PROJECT_ROOT / "dws-object-ontology" / "references" / "object_checks.py").read_text(encoding="utf-8")

    def test_claim_language_is_the_one_the_asset_skill_uses(self):
        assert oc.evaluate_claim("key_cnt = row_cnt and v in ('个人', '企业')", {
            "columns": ["key_cnt", "row_cnt", "v"], "rows": [["400", "400", "个人"]]}) is True
        assert oc.evaluate_claim("diff_cnt = 0", {"columns": ["diff_cnt"], "rows": [["16"]]}) is False
        assert oc.evaluate_claim("orphan_cnt = 0", {"columns": ["orphan_cnt"], "rows": [[""]]}) is None
        with pytest.raises(oc.CheckError):
            oc.compile_claim("__import__('os').system('x')")


class TestProfileScript:
    def test_one_statement_per_key_column_with_the_tables_own_filters(self, facts):
        script = oc.build_profile_script(facts)
        keys = oc.key_columns(facts)
        assert keys["DWB_OPP_PLAN_D"] == ["plan_id", "opp_id", "opp_name", "cust_id", "data_date"]   # 按列在表里的顺序
        assert keys["DIM_CUSTOMER"] == ["cust_id", "cust_name", "manager_id"]
        plan = [s for s in script["statements"] if s["asset"] == "DWB_OPP_PLAN_D" and s["column"] == "opp_id"][0]
        assert plan["sql"] == ("SELECT COUNT(*) AS row_cnt, COUNT(DISTINCT opp_id) AS distinct_cnt, "
                               "SUM(CASE WHEN opp_id IS NULL THEN 1 ELSE 0 END) AS null_cnt\n"
                               "FROM dws.dwb_opp_plan_d\nWHERE data_date = '<数据日期>'")
        cust = [s for s in script["statements"] if s["asset"] == "DIM_CUSTOMER" and s["column"] == "cust_id"][0]
        assert cust["sql"].endswith("FROM dws.dim_customer") and "WHERE" not in cust["sql"]
        assert [s["id"] for s in script["statements"]] == [f"S{i:03d}" for i in range(1, len(script["statements"]) + 1)]
        assert script["skipped"] == []

    def test_rendered_script_is_readonly_and_says_how_to_log(self, facts):
        text = oc.render_script_sql(oc.build_profile_script(facts))
        assert text.startswith("-- 关联列画像脚本") and "--stage log-profile --result-file" in text and "<数据日期>" in text
        assert "-- [S001] DIM_CUSTOMER.cust_id：行数、去重数、空值数" in text and ";\n" in text
        bad = oc.build_profile_script(facts)
        bad["statements"][0]["sql"] = "DELETE FROM t"
        with pytest.raises(ValueError, match="不是只读查询"):
            oc.render_script_sql(bad)

    def test_table_without_target_is_skipped_and_stated(self, facts):
        import copy
        f = copy.deepcopy(facts)
        f["assets"][0]["table"] = ""
        script = oc.build_profile_script(f)
        assert script["skipped"] == ["DIM_CUSTOMER"] and "没有目标表、无法画像的表" in oc.render_script_sql(script)


class TestLogAndJudge:
    def test_profile_merges_each_statement_into_one_row(self, facts):
        script = oc.build_profile_script(facts)
        tables = [{"columns": ["row_cnt", "distinct_cnt", "null_cnt"], "rows": [["60", "60", "0"]]}] * 2
        entry = oc.make_profile(tables, {"script_id": "profile_object", "statements": script["statements"][:2]}, logged_at="T")
        ev = oc.judge([entry])
        assert ev["profile"]["rows"][0] == {"asset": "DIM_CUSTOMER", "column": "cust_id", "row_cnt": 60, "distinct_cnt": 60, "null_cnt": 0}
        assert ev["checks"] == [] and ev["errors"] == []
        with pytest.raises(oc.CheckError, match="画像结果为空"):
            oc.make_profile([{"columns": ["row_cnt"], "rows": []}])

    def test_checks_are_numbered_in_order_and_bad_records_are_isolated(self, tmp_path):
        good = oc.make_check("每个方案都能关联到机会点", "SELECT …", [{"columns": ["orphan_cnt"], "rows": [["0"]]}],
                             kind="引用完整性", claim="orphan_cnt = 0", assets=["DWB_OPP_PLAN_D", "DWB_OPP_INFO_D"])
        none = oc.make_check("平均每个机会点几个方案", "SELECT …", [{"columns": ["plans_per_opp"], "rows": [["1.96"]]}])
        bad = {"type": "check", "purpose": "x", "sql": "SELECT 1", "claim": "a.__class__", "columns": ["a"], "rows": [["1"]]}
        ev = oc.judge([good, none, bad, {"type": "weird"}, "junk"])
        assert [(c["id"], c["holds"]) for c in ev["checks"]] == [("O001", True), ("O002", None)]
        assert ev["checks"][0]["assets"] == ["DWB_OPP_PLAN_D", "DWB_OPP_INFO_D"] and ev["checks"][0]["kind"] == "引用完整性"
        assert [e["id"] for e in ev["errors"]] == ["O003", "O004", "O005"] and "只能写列名" in ev["errors"][0]["error"]   # 坏记录各占一个号
        # 编号按内容派生：重跑、换顺序、中间删一笔，同一笔检查的编号都不变；删掉的编号不复用
        ev2 = oc.judge([none, bad, good], ev["ids"])
        assert [(c["purpose"], c["id"]) for c in ev2["checks"]] == [("平均每个机会点几个方案", "O002"), ("每个方案都能关联到机会点", "O001")]
        ev3 = oc.judge([good, {"type": "check", "purpose": "新的一笔", "sql": "SELECT 2", "claim": "", "columns": ["a"], "rows": [["1"]]}], ev2["ids"])
        assert [c["id"] for c in ev3["checks"]] == ["O001", "O006"]                        # O002–O005 不复用
        ev4 = oc.judge([good, good], ev3["ids"])
        assert [c["id"] for c in ev4["checks"]] == ["O001"]                               # 同一笔记了两次只留一次
        with pytest.raises(oc.CheckError, match="只能写列名"):       # 写法认不出的主张在记账时就拒
            oc.make_check("x", "SELECT 1", [{"columns": ["a"], "rows": [["1"]]}], claim="a.__class__")

    def test_make_check_requires_purpose_sql_result_and_claim_columns(self):
        with pytest.raises(oc.CheckError, match="要写目的"):
            oc.make_check("", "SELECT 1", [{"columns": [], "rows": []}])
        with pytest.raises(oc.CheckError, match="要带 SQL"):
            oc.make_check("p", "", [{"columns": [], "rows": []}])
        with pytest.raises(oc.CheckError, match="结果为空"):
            oc.make_check("p", "SELECT 1", [])
        with pytest.raises(oc.CheckError, match="不在结果里"):
            oc.make_check("p", "SELECT 1", [{"columns": ["a"], "rows": [["1"]]}], claim="b = 0")

    def test_log_file_roundtrip(self, tmp_path):
        log = tmp_path / "data_log.jsonl"
        assert oc.read_log(log) == []
        assert oc.append_log(log, {"type": "check", "claim": "a = 1"}) == 1
        assert oc.append_log(log, {"type": "profile"}) == 2
        assert [e["type"] for e in oc.read_log(log)] == ["check", "profile"]
        log.write_text("{not json\n", encoding="utf-8")
        with pytest.raises(oc.CheckError, match="第 1 行不是合法 JSON"):
            oc.read_log(log)

    def test_evidence_side_car(self, tmp_path):
        assert oc.load_evidence(tmp_path) == {"checks": [], "profile": None, "errors": []}
        oc.save_evidence({"checks": [{"id": "O001", "holds": True}], "profile": None, "errors": []}, tmp_path / "w")
        assert oc.check_map(oc.load_evidence(tmp_path / "w")) == {"O001": {"id": "O001", "holds": True}}
        (tmp_path / "w" / "data_evidence.json").write_text("[1]", encoding="utf-8")
        assert oc.load_evidence(tmp_path / "w") == {"checks": [], "profile": None, "errors": []}


class TestReportAndCited:
    def test_cited_ids_keeps_order_and_dedupes(self):
        assert oc.cited_ids(["O002 每个方案都能关联", "见 O001、O002；O010", ""]) == ["O002", "O001", "O010"]
        assert oc.cited_ids("没有编号") == [] and oc.cited_ids([]) == []

    def test_report_lists_profile_checks_and_undecidable_records(self):
        ev = {"checks": [{"id": "O001", "kind": "引用完整性", "assets": ["A", "B"], "purpose": "能关联吗", "claim": "orphan_cnt = 0",
                          "holds": True, "note": "", "sql": "", "scope": "", "columns": [], "rows": [], "logged_at": ""},
                         {"id": "O002", "kind": "基数", "assets": [], "purpose": "平均几个", "claim": "", "holds": None,
                          "note": "", "sql": "", "scope": "", "columns": [], "rows": [], "logged_at": ""}],
              "profile": {"rows": [{"asset": "A", "column": "opp_id", "row_cnt": 180, "distinct_cnt": 92, "null_cnt": 0}],
                          "logged_at": "T"},
              "errors": [{"id": "O003", "error": "主张写法认不出"}]}
        text = oc.render_verification_report(ev, "机会点")
        for must in ("# 数据检查报告：机会点", "检查 2 笔：成立 1｜不成立 0", "| A | opp_id | 180 | 92 | 0 |",
                     "| O001 | 引用完整性 | A、B | 能关联吗 | 恒等式 `orphan_cnt = 0` | 成立 |",
                     "| O002 | 基数 |  | 平均几个 |  `` | 只留证，不判 |",
                     "## 判不了的记录", "- O003：主张写法认不出"):
            assert must in text, must
        empty = oc.render_verification_report({"checks": [], "profile": None, "errors": []})
        assert "# 数据检查报告\n" in empty and "还没有记录关联列画像" in empty and "还没有记录任何数据检查" in empty
