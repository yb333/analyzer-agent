"""数据检查记录（ontology_checks，本体技能）测试——模型主导的数据验证。

工具不再生成带判断的查询：只起草一份纯统计的基础画像，并按别名判模型记下的检查。
在 sqlite 假库上验证：
- 基础画像脚本只含事实（行数 + 各列非空数/去重数/最小最大），只读、可限定范围
- 结果文本解析：CSV / 制表符 / Markdown 表格 / 多表
- 检查记录的合约：类型、字段数、结果列别名
- 判主张：唯一性、非空、实际取值、引用完整性、重算、留证；基础画像逐列记事实
- 校验层的查询接口（有没有数据支撑）与必验门（行数 + 所声明粒度键的唯一性成立）

运行:
    pytest tests/test_ontology_checks.py -v
"""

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

import ontology_checks as ovc  # noqa: E402
from _golden import build_pack, log_all_checks  # noqa: E402
from _sqlite_sim import MODEL_CHECKS, make_db, run_sql, to_csv  # noqa: E402

T = "dws.dwb_cust_asset_d"


@pytest.fixture
def pack():
    return build_pack()


@pytest.fixture
def con():
    return make_db()


def _checked(dup=False):
    p = build_pack()
    c = make_db(dup=dup)
    entries = log_all_checks(p, c)
    return p, c, entries


def _fid(pack, name):
    return next(f["id"] for f in pack["fields"] if f["name"] == name)


class TestProfileScriptIsFactsOnly:
    def test_rows_and_column_chunks_only(self, pack):
        script = ovc.build_profile_script(pack)
        kinds = [s["kind"] for s in script["statements"]]
        assert kinds[0] == "rows" and kinds.count("columns") == 7 and len(kinds) == 8
        assert {s["check"] for s in script["statements"]} == {"row_count", "profile"}
        covered = [i for s in script["statements"] if s["kind"] == "columns" for i in s["field_ids"]]
        assert covered == [f["id"] for f in pack["fields"]]

    def test_no_judgement_queries(self, pack):
        """不含粒度检查、不含取值 Top-N：那些是模型按自己的疑问决定要不要查的。"""
        sql = ovc.render_script_sql(ovc.build_profile_script(pack))
        for word in ("DISTINCT cust_id, data_date", "GROUP BY", "ORDER BY", "LIMIT", "FETCH"):
            assert word not in sql, word

    def test_readonly_single_statement_and_scope(self, pack):
        script = ovc.build_profile_script(pack, scope="data_date = '2026-12-18'")
        ovc.ensure_readonly(script)
        assert all("WHERE data_date = '2026-12-18'" in s["sql"] for s in script["statements"])
        assert "COUNT(cust_id) AS F001_notnull" in script["statements"][1]["sql"]
        assert "COUNT(DISTINCT cust_id) AS F001_distinct" in script["statements"][1]["sql"]
        with pytest.raises(ValueError):
            ovc.ensure_readonly({"statements": [{"id": "X", "sql": "DELETE FROM t"}]})
        with pytest.raises(ValueError):
            ovc.ensure_readonly({"statements": [{"id": "X", "sql": "SELECT 1; DROP TABLE t"}]})


class TestParseResultText:
    def test_csv_tsv_markdown(self):
        assert ovc.parse_result_text("row_cnt\n400\n") == [{"columns": ["row_cnt"], "rows": [["400"]]}]
        assert ovc.parse_result_text("key_cnt\trow_cnt\n400\t400") == [
            {"columns": ["key_cnt", "row_cnt"], "rows": [["400", "400"]]}]
        md = "| v | n |\n|---|---|\n| 个人 | 195 |\n| 企业 | 205 |"
        assert ovc.parse_result_text(md) == [{"columns": ["v", "n"], "rows": [["个人", "195"], ["企业", "205"]]}]
        assert ovc.parse_result_text("") == [] and ovc.parse_result_text("\n \n") == []

    def test_multiple_tables_and_quoted_commas(self):
        text = 'F001_notnull,F001_distinct\n400,100\n\nF002_notnull,F002_distinct\n400,7\n'
        tables = ovc.parse_result_text(text)
        assert [t["columns"] for t in tables] == [["F001_notnull", "F001_distinct"], ["F002_notnull", "F002_distinct"]]
        quoted = ovc.parse_result_text('v,n\n"a,b",3\n')
        assert quoted[0]["rows"] == [["a,b", "3"]]

    def test_roundtrip_from_sqlite(self, con):
        table = run_sql(con, f"SELECT COUNT(*) AS row_cnt FROM {T}")
        assert ovc.parse_result_text(to_csv(table))[0]["rows"] == [["400"]]


class TestMakeCheckContract:
    def test_rejects_bad_input(self, pack):
        one = [{"columns": ["x"], "rows": [[1]]}]
        with pytest.raises(ovc.CheckError, match="不认识"):
            ovc.make_check(pack, "grain", [], "", "SELECT 1", one)
        with pytest.raises(ovc.CheckError, match="不存在"):
            ovc.make_check(pack, "unique", ["F999"], "", "SELECT 1", one)
        with pytest.raises(ovc.CheckError, match="缺列"):
            ovc.make_check(pack, "unique", ["F001"], "", "SELECT 1", one)
        with pytest.raises(ovc.CheckError, match="只带 1 个字段"):
            ovc.make_check(pack, "not_null", ["F001", "F002"], "", "SELECT 1",
                          [{"columns": ["null_cnt"], "rows": [[0]]}])
        with pytest.raises(ovc.CheckError, match="至少要带 1 个字段"):
            ovc.make_check(pack, "unique", [], "", "SELECT 1",
                          [{"columns": ["key_cnt"], "rows": [[1]]}])
        with pytest.raises(ovc.CheckError, match="结果为空"):
            ovc.make_check(pack, "row_count", [], "", "SELECT 1", [])

    def test_fields_by_name_or_id_and_entry_shape(self, pack):
        entry = ovc.make_check(pack, "unique", ["cust_id", "F128"], "粒度", "SELECT …",
                              [{"columns": ["key_cnt", "row_cnt"], "rows": [["400", "400"]]}])
        assert entry["fields"] == ["F001", "F128"]
        assert set(entry) == {"check", "fields", "purpose", "scope", "sql", "columns", "rows", "logged_at"}

    def test_profile_merges_tables(self, pack):
        tables = [{"columns": ["F001_notnull", "F001_distinct"], "rows": [["400", "100"]]},
                  {"columns": ["F002_notnull"], "rows": [["400"]]}]
        entry = ovc.make_check(pack, "profile", [], "", "SELECT …", tables)
        assert entry["columns"] == ["F001_notnull", "F001_distinct", "F002_notnull"]
        assert entry["rows"] == [["400", "100", "400"]]

    def test_other_needs_no_fields(self, pack):
        entry = ovc.make_check(pack, "other", [], "留证", "SELECT 1", [{"columns": ["n"], "rows": [[1]]}])
        assert entry["fields"] == []


class TestJudgeChecks:
    def test_every_model_check_executes_and_judges(self):
        p, _, entries = _checked()
        checks = p["data_evidence"]["checks"]
        assert [c["check"] for c in checks] == ["row_count", "profile"] + [c["check"] for c in MODEL_CHECKS]
        assert p["data_evidence"]["errors"] == []
        assert checks[0]["verdict"] == {"row_cnt": 400.0}
        assert checks[1]["verdict"] == {"columns_profiled": 528}        # 132 列 × 4 个指标
        assert checks[2]["verdict"] == {"key_cnt": 400.0, "row_cnt": 400.0, "unique": True}
        assert checks[4]["verdict"]["values"] == ["企业", "个人"]
        assert checks[6]["verdict"]["holds"] is True
        assert checks[7]["verdict"] == {"null_cnt": 36.0, "row_cnt": 400.0, "holds": False, "null_rate": 0.09}
        assert checks[8]["verdict"] == {"orphan_cnt": 0.0, "holds": True}
        assert checks[9]["verdict"] == {} and checks[9]["id"] == "C010"

    def test_profile_facts_per_column(self):
        p, _, _ = _checked()
        de = p["data_evidence"]
        assert de["rows"] == 400
        assert len(de["fields"]) == 132
        f001 = de["fields"]["F001"]
        assert {"notnull": 400, "distinct": 100, "null_rate": 0.0}.items() <= f001.items()
        assert f001["min"] == "C00001" and f001["max"] == "C00100"
        assert de["fields"]["F006"]["distinct"] == 100             # 证件号 100 个不同值（每天重复）
        flags = ovc.field_flags(p)
        by = {f["name"]: flags.get(f["id"]) for f in p["fields"]}
        assert by["etl_cycle"] == "constant" and by["del_flag"] == "constant" and by["region_lvl"] == "constant"
        assert by["cust_type"] == "binary" and by["is_hold_dep"] == "binary"
        assert "all_null" not in flags.values()

    def test_unique_uses_known_row_count_when_absent(self, pack, con):
        entry = ovc.make_check(pack, "row_count", [], "", "SELECT …",
                              [run_sql(con, f"SELECT COUNT(*) AS row_cnt FROM {T}")])
        ovc.judge_checks(pack, [entry])
        alone = ovc.make_check(pack, "unique", ["cust_id"], "", "SELECT …",
                              [{"columns": ["key_cnt"], "rows": [["100"]]}])
        ovc.judge_checks(pack, [entry, alone])
        assert pack["data_evidence"]["checks"][1]["verdict"] == {"key_cnt": 100.0, "row_cnt": 400.0, "unique": False}

    def test_data_refutes_declared_grain(self):
        """数据否证：声明的主键在数据里重复——唯一性检查给出「不成立」，必验门过不了。"""
        p, _, _ = _checked(dup=True)
        checks = p["data_evidence"]["checks"]
        assert checks[2]["verdict"]["unique"] is False
        assert checks[2]["verdict"]["key_cnt"] == 400 and p["data_evidence"]["rows"] == 402
        assert ovc.mandatory_status(p, ["F001", "F128"])["verified"] is False
        assert "不成立" in ovc.render_verification_report(p, ["F001", "F128"])

    def test_recompute_check(self, pack, con):
        entry = ovc.make_check(pack, "recompute", ["acct_cnt"], "重算账户总数", "SELECT …",
                              [run_sql(con, "SELECT COUNT(*) AS diff_cnt FROM "
                                             "(SELECT cust_id, data_date, acct_cnt FROM dws.dwb_cust_asset_d) t")])
        ovc.judge_checks(pack, [entry])
        assert pack["data_evidence"]["checks"][0]["verdict"] == {"holds": False, "diff_cnt": 400.0}

    def test_bad_entry_is_isolated(self, pack, con):
        good = ovc.make_check(pack, "row_count", [], "", "SELECT …",
                             [run_sql(con, f"SELECT COUNT(*) AS row_cnt FROM {T}")])
        bad = dict(good, check="unique", fields=["F001"], columns=["nothing"], rows=[["x"]])
        de = ovc.judge_checks(pack, [good, bad])
        assert de["rows"] == 400 and len(de["errors"]) == 1 and de["errors"][0]["id"] == "C002"
        assert "缺列 ['key_cnt']" in de["errors"][0]["error"]
        assert pack["data_evidence"]["checks"][1]["verdict"] == {}
        assert "判不了的记录" in ovc.render_verification_report(pack)

    def test_judging_is_idempotent(self):
        p, _, entries = _checked()
        before = p["data_evidence"]
        ovc.judge_checks(p, entries)
        assert p["data_evidence"] == before


class TestSupportQueries:
    def test_unique_holds_values(self):
        p, _, _ = _checked()
        grain = [_fid(p, "cust_id"), _fid(p, "data_date")]
        assert ovc.unique_verdict(p, grain) is True
        assert ovc.unique_verdict(p, [_fid(p, "cert_no"), _fid(p, "data_date")]) is True
        assert ovc.unique_verdict(p, [_fid(p, "cust_id")]) is None          # 没单独查过
        assert ovc.unique_verdict(p, ["F999"]) is None
        assert ovc.holds(p, "not_null", [_fid(p, "cust_name")]) is True
        assert ovc.holds(p, "not_null", [_fid(p, "contact_phone")]) is False
        assert ovc.holds(p, "ref_integrity", [_fid(p, "region_id")]) is True
        assert ovc.actual_values(p, _fid(p, "cust_lvl")) == ["A", "D", "C", "B"]
        assert ovc.actual_values(p, _fid(p, "cust_name")) == []

    def test_latest_check_wins(self, pack, con):
        first = ovc.make_check(pack, "unique", ["cust_id"], "", "SELECT …",
                              [{"columns": ["key_cnt"], "rows": [["1"]]}])
        second = ovc.make_check(pack, "unique", ["cust_id"], "", "SELECT …",
                               [{"columns": ["key_cnt", "row_cnt"], "rows": [["400", "400"]]}])
        ovc.judge_checks(pack, [first])
        assert ovc.unique_verdict(pack, ["F001"]) is None
        ovc.judge_checks(pack, [first, second])
        assert ovc.unique_verdict(pack, ["F001"]) is True

    def test_no_evidence_before_any_check(self, pack):
        de = ovc.judge_checks(pack, [])
        assert de == {"checks": [], "rows": None, "fields": {}, "errors": []}
        assert ovc.mandatory_status(pack, ["F001", "F128"]) == {
            "rows": False, "grain_unique": None, "grain_done": False, "verified": False, "check_count": 0}
        assert pack["data_evidence"] == de


class TestMandatoryGate:
    def test_needs_rows_and_grain_uniqueness(self):
        p, _, _ = _checked()
        grain = [_fid(p, "cust_id"), _fid(p, "data_date")]
        assert ovc.mandatory_status(p, grain) == {
            "rows": True, "grain_unique": True, "grain_done": True, "verified": True, "check_count": 10}
        assert ovc.mandatory_status(p, [_fid(p, "cust_id")])["verified"] is False   # 没查过这组键

    def test_rows_alone_are_not_enough(self, pack, con):
        entry = ovc.make_check(pack, "row_count", [], "", "SELECT …",
                              [run_sql(con, f"SELECT COUNT(*) AS row_cnt FROM {T}")])
        ovc.judge_checks(pack, [entry])
        ms = ovc.mandatory_status(pack, ["F001", "F128"])
        assert ms["rows"] is True and ms["verified"] is False


class TestLogFile:
    def test_append_and_read(self, tmp_path):
        log = tmp_path / "evidence" / "data_log.jsonl"
        assert ovc.read_log(log) == []
        assert ovc.append_log(log, {"check": "row_count", "note": "中文"}) == 1
        assert ovc.append_log(log, {"check": "unique"}) == 2
        assert ovc.read_log(log) == [{"check": "row_count", "note": "中文"}, {"check": "unique"}]

    def test_invalid_line(self, tmp_path):
        log = tmp_path / "data_log.jsonl"
        log.write_text("{not json}\n", encoding="utf-8")
        with pytest.raises(ovc.CheckError, match="第 1 行不是合法 JSON"):
            ovc.read_log(log)


class TestReport:
    def test_report_content(self):
        p, _, _ = _checked()
        report = ovc.render_verification_report(p, [_fid(p, "cust_id"), _fid(p, "data_date")])
        assert "已记录检查 10 笔｜行数：400" in report and "**已验证**" in report
        assert "| C003 | 唯一性 | cust_id, data_date | 每个客户每个日期一行吗（粒度） | 成立（400 个不同键 = 行数 400） |" in report
        assert "| C008 | 非空 | contact_phone | 联系电话是不是每行都有（决定它算不算必有属性） | 不成立（null_cnt=36） |" in report
        assert "| C010 | 留证 | — | 留证：各区域等级分布（给待裁决里「等级是否与区域相关」作材料） | 不判（留证） |" in report
        assert "常量列：region_lvl, etl_cycle, etl_time, data_src, del_flag" in report
        assert "400.0" not in report

    def test_report_before_any_check(self, pack):
        ovc.judge_checks(pack, [])
        report = ovc.render_verification_report(pack, ["F001"])
        assert "还没有记录任何数据检查" in report and "未检查" in report and "没有基础画像记录" in report
