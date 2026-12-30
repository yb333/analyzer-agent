"""数据检查（ontology_checks，本体技能）测试——模型写主张，工具算真假。

工具不生成带判断的查询、不约定别名：只起草一份纯统计的基础画像，并把模型记下的每笔检查
按它自己写的那句主张对着结果算成 成立 / 不成立 / 判不了。在 sqlite 假库上验证：
- 基础画像脚本只含事实（行数 + 各列非空数/去重数/最小最大），只读、可限定范围
- 结果文本解析：CSV / 制表符 / Markdown 表格 / 多表
- 主张：认什么写法（含 SQL 习惯的 = 和 <>）、逐行全真才算成立、什么情况判不了、危险写法一律拒绝
- 记录：缺目的/SQL/结果、字段不存在、主张的列不在结果里 → CheckError；画像多表并成一行
- 整体重算：每笔检查的结论、画像逐列事实、坏记录隔离、可重复执行
- 说明书这一侧的查询：引用的检查编号、恰好针对某组列的检查、粒度键是否被验证、实际取值

运行:
    pytest tests/test_ontology_checks.py -v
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

import ontology_checks as ovc  # noqa: E402
import ontology_view as ov  # noqa: E402
from _golden import log_all_checks, make_asset_dir, run_profile  # noqa: E402
from _reference_manual import reference_manual  # noqa: E402
from _sqlite_sim import MODEL_CHECKS, make_db, run_sql, to_csv, to_json  # noqa: E402

T = "dws.dwb_cust_asset_d"
EMPTY = {"checks": [], "profile": None, "rows": None, "fields": {}, "facts": {}, "raw": {}, "statements": {}, "errors": [], "ids": {},
         "surprises": []}


@pytest.fixture(scope="module")
def asset_dir(tmp_path_factory) -> Path:
    return make_asset_dir(tmp_path_factory.mktemp("asset"))


@pytest.fixture
def dossier(asset_dir) -> dict:
    return ov.load_dossier(asset_dir, with_data=False)


@pytest.fixture
def con():
    return make_db()


def _checked(asset_dir, dup=False):
    d = ov.load_dossier(asset_dir, with_data=False)
    c = make_db(dup=dup)
    entries = log_all_checks(d, c)
    return d, c, entries


def _fid(d, name):
    return next(f["id"] for f in d["fields"] if f["name"] == name)


def _table(columns, rows):
    return {"columns": columns, "rows": rows}


class TestProfileScriptIsFactsOnly:
    def test_upfront_is_rows_columns_and_key_analysis(self, dossier):
        """全景第一步 prepare 时一次出全：行数 + 每 20 列一条的列指标 + 候选粒度键分析（DDL 就能定的），全是必做 P0。"""
        script = ovc.build_profile_script(dossier)
        kinds = [s["kind"] for s in script["statements"]]
        assert kinds[0] == "rows" and kinds.count("columns") == 7 and kinds.count("key") == 3 and len(kinds) == 11
        covered = [i for s in script["statements"] if s["kind"] == "columns" for i in s["field_ids"]]
        assert covered == [f["id"] for f in dossier["fields"]]
        assert all(s["tier"] == "must" and s["priority"] == 0 for s in script["statements"])
        assert script["plan"] == {"upfront": 11, "must": 11, "ask": 0, "check": 0}

    def test_no_judgement_queries_and_header_says_how_to_log(self, dossier):
        """不含取值 Top-N、不含模型自己疑问的查询：那些要等形态出来按规则追加，或模型问到了才出。"""
        sql = ovc.render_script_sql(ovc.build_profile_script(dossier))
        for word in ("ORDER BY", "LIMIT", "FETCH"):
            assert word not in sql, word
        assert "DISTINCT cust_id, data_date" in sql                          # 候选粒度键的唯一性是事实，第一步就算
        assert "--stage log-profile --result-file profile/results 记下" in sql and "dbkit" in sql

    def test_each_statement_is_its_own_runnable_file(self, dossier, tmp_path):
        """内网的库访问工具只认 select / with 开头的单条脚本：每条语句一个文件，第一行就是语句本身，不带注释和分号。"""
        script = ovc.build_profile_script(dossier)
        files = ovc.write_script_files(script, tmp_path / "profile")
        assert len(files) == len(script["statements"]) == 11
        for f, s in zip(files, script["statements"]):
            text = f.read_text(encoding="utf-8")
            assert text.splitlines()[0].upper().startswith("SELECT") and ";" not in text and not text.lstrip().startswith("--")
            assert s["id"].replace(" ", "_") in f.name or s["id"] in f.name
        assert files[0].name.startswith("01_") and files[-1].name.startswith("11_")

    def test_readonly_single_statement_and_scope(self, dossier):
        script = ovc.build_profile_script(dossier, scope="data_date = '2026-12-18'")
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

    def test_real_world_noise_is_dropped(self, tmp_path):
        """内网实测暴露的四种：BOM 不剥、dbkit 的脚注被当成一张表、纯竖线分隔不认、表格边框行当成数据。"""
        assert ovc.parse_result_text("\ufefforphan_cnt\n3\n\n_1 rows in 456 ms_\n") == [
            {"columns": ["orphan_cnt"], "rows": [["3"]]}]
        assert ovc.parse_result_text("a|b|c\n1|2|3\n") == [{"columns": ["a", "b", "c"], "rows": [["1", "2", "3"]]}]
        psql = " v | n \n---+---\n 个人 | 195\n(1 row)\n\nTime: 2.5 ms\n"
        assert ovc.parse_result_text(psql) == [{"columns": ["v", "n"], "rows": [["个人", "195"]]}]
        mysql = "+----+----+\n| a  | b  |\n+----+----+\n| 1  | 2  |\n+----+----+\n2 rows in set (0.01 sec)\n"
        assert ovc.parse_result_text(mysql) == [{"columns": ["a", "b"], "rows": [["1", "2"]]}]
        two = "orphan_cnt\n0\n_1 rows in 3 ms_\n\ndiff_cnt\n16\n_1 rows in 2 ms_\n"      # 两条语句的结果拼在一起
        assert [t["rows"] for t in ovc.parse_result_text(two)] == [[["0"]], [["16"]]]
        f = tmp_path / "r.txt"
        f.write_text("\ufeffx\n1\n", encoding="utf-8")
        assert ovc.parse_result_file(f) == [{"columns": ["x"], "rows": [["1"]]}]

    def test_multiline_text_cells_do_not_break_the_table(self):
        """内网实测：字符串列取 MAX 带回多行文本，CSV 里是带引号的多行单元——按行切会把一行劈成两行，画像整段丢失。"""
        text = 'F001_notnull,F001_max,F002_notnull\n400,"第一行\n\n第二行",400\n\n_1 rows in 456 ms_\n'
        assert ovc.parse_result_text(text) == [{"columns": ["F001_notnull", "F001_max", "F002_notnull"],
                                                "rows": [["400", "第一行\n\n第二行", "400"]]}]
        assert ovc.parse_result_text('a,b\n1,"say ""hi"""\n') == [{"columns": ["a", "b"], "rows": [["1", 'say "hi"']]}]
        assert ovc.parse_result_text('a,b\nx,5" 管径\n') == [{"columns": ["a", "b"], "rows": [["x", '5" 管径']]}]   # 引号在单元中间：照原样留

    def test_roundtrip_from_sqlite(self, con):
        table = run_sql(con, f"SELECT COUNT(*) AS row_cnt FROM {T}")
        assert ovc.parse_result_text(to_csv(table))[0]["rows"] == [["400"]]


class TestClaim:
    def test_comparisons_and_sql_habits(self):
        t = _table(["key_cnt", "row_cnt"], [["400", "400"]])
        assert ovc.evaluate_claim("key_cnt = row_cnt", t) is True            # SQL 习惯的单个 =
        assert ovc.evaluate_claim("key_cnt == row_cnt", t) is True
        assert ovc.evaluate_claim("key_cnt = row_cnt", _table(["key_cnt", "row_cnt"], [["400", "402"]])) is False
        assert ovc.evaluate_claim("key_cnt <> row_cnt", _table(["key_cnt", "row_cnt"], [["400", "402"]])) is True
        assert ovc.evaluate_claim("n >= 1 and n <= 5", _table(["n"], [["3"]])) is True
        assert ovc.evaluate_claim("diff_cnt = 0", _table(["diff_cnt"], [["0.0"]])) is True
        assert ovc.evaluate_claim("rate < 0.01", _table(["rate"], [["0.09"]])) is False
        assert ovc.evaluate_claim("a + b = 3 and not a = 2", _table(["a", "b"], [["1", "2"]])) is True
        assert ovc.evaluate_claim("a / 2 >= 0.5", _table(["a"], [["1"]])) is True

    def test_strings_in_and_case_insensitive_columns(self):
        t = _table(["V", "n"], [["个人", "5"], ["企业", "6"]])
        assert ovc.evaluate_claim("v in ('个人', '企业')", t) is True          # 列名不分大小写
        assert ovc.evaluate_claim("v in ('个人', '企业')", _table(["v"], [["个人"], ["其他"]])) is False
        assert ovc.evaluate_claim("v = 'x' or v = 'y'", _table(["v"], [["y"]])) is True
        assert ovc.evaluate_claim("v = 'a=b'", _table(["v"], [["a=b"]])) is True   # 引号里的 = 不动
        assert ovc.evaluate_claim("v not in ('x')", _table(["v"], [["y"]])) is True

    def test_every_row_must_hold(self):
        t = _table(["v", "n"], [["个人", "5"], ["企业", "0"]])
        assert ovc.evaluate_claim("n > 0", t) is False
        assert ovc.evaluate_claim("n >= 0", t) is True

    def test_multi_row_results_with_aggregates(self):
        """多行结果不用改成一行：按列汇总再比（max / min / sum / count / distinct / count_rows），或按行 all / any。"""
        t = _table(["stage", "n", "flag"], [["a", "5", "1"], ["b", "7", "0"], ["c", "", "1"]])
        assert ovc.evaluate_claim("max(n) < 10", t) is True and ovc.evaluate_claim("max(n) < 6", t) is False
        assert ovc.evaluate_claim("sum(n) = 12", t) is True                          # 空值不计
        assert ovc.evaluate_claim("count(n) = 2 and distinct(flag) = 2 and count_rows() = 3", t) is True
        assert ovc.evaluate_claim("max(n) / sum(n) < 0.6", t) is True
        assert ovc.evaluate_claim("all(flag = 1)", t) is False and ovc.evaluate_claim("any(flag = 0)", t) is True
        assert ovc.evaluate_claim("all(flag = 1)", _table(["flag"], [["1"], [""]])) is True     # 空值行不参与：有真行、没有假行 → 成立
        assert ovc.evaluate_claim("all(flag = 1)", _table(["flag"], [[""], [""]])) is None     # 一行都没参与 → 判不了
        assert ovc.evaluate_claim("sum(stage) = 0", t) is None                       # 字符串加不了
        assert ovc.evaluate_claim("max(n) > 0", _table(["n"], [])) is None           # 没有行
        assert ovc.claim_names("max(n) / sum(n) < 0.6 and count_rows() = 3") == ["n"]   # 函数名不是列
        for bad in ("avg(n) > 1", "max(n, m) > 1", "max() > 1", "count_rows(n) > 1", "os.system(1)", "max(n)(m) > 1"):
            with pytest.raises(ovc.CheckError):
                ovc.compile_claim(bad)

    def test_null_predicates(self):
        """内网实测：空值让主张判不了、不支持 is null。现在：x is null / x is not null 认；空值行不判违规。"""
        t = _table(["v", "n"], [["a", "1"], [None, "2"], ["b", ""]])
        assert ovc.evaluate_claim("all(v is not null)", t) is False
        assert ovc.evaluate_claim("all(v is null or n > 0)", t) is True             # b 行是"未知"（假 或 空值）：按 SQL 习惯不判违规、不参与
        assert ovc.evaluate_claim("all(v is null or n > 0)", _table(["v", "n"], [["b", "0"]])) is False
        assert ovc.evaluate_claim("v is null or n is null", _table(["v", "n"], [[None, "1"], ["b", None]])) is True
        assert ovc.evaluate_claim("isnull(v)", _table(["v"], [[None]])) is True
        assert ovc.evaluate_claim("notnull(v)", _table(["v"], [["x"]])) is True
        assert ovc.evaluate_claim("(a + b) is not null and (a + b) IS NULL", _table(["a", "b"], [["1", None]])) is False
        assert ovc.claim_names("max(n) < 5 and v is null") == ["n", "v"]
        assert ovc.evaluate_claim("count(v) = 1 and count_rows() = 2", _table(["v"], [["x"], [None]])) is True

    def test_undecidable_is_not_false(self):
        assert ovc.evaluate_claim("a = 1", _table(["a"], [])) is None             # 结果为空
        assert ovc.evaluate_claim("a = 1", _table(["b"], [["1"]])) is None         # 列不在结果里
        assert ovc.evaluate_claim("a = 1", _table(["a"], [[None]])) is None        # 单元是空值：这一行不参与，一行都没参与就判不了
        assert ovc.evaluate_claim("a = 1", _table(["a"], [["NULL"]])) is None
        assert ovc.evaluate_claim("a = 1", _table(["a"], [["1"], [None]])) is True  # 有空值行也有真行：成立（没参与的行数见 explain_claim）
        assert ovc.evaluate_claim("a > 1", _table(["a"], [["x"]])) is None         # 数与字符串比不出大小
        assert ovc.evaluate_claim("a / b = 1", _table(["a", "b"], [["1", "0"]])) is None
        assert ovc.evaluate_claim("", _table(["a"], [["1"]])) is None              # 没写主张

    @pytest.mark.parametrize("bad", [
        '__import__("os").system("x")', "a.__class__", "a[0] = 1", "a[0]", "lambda: 1", "f'{a}'", "a if b else c",
        "a := 1", "a ** 3", "[x for x in a]", "a; b", "a = 1; import os", "open('x')", "a.b.c"])
    def test_dangerous_or_unknown_syntax_is_rejected(self, bad):
        with pytest.raises(ovc.CheckError):
            ovc.compile_claim(bad)

    def test_compile_and_names(self):
        assert ovc.compile_claim("  ") is None and ovc.claim_names("") == []
        assert ovc.claim_names("Key_Cnt = row_CNT and v in ('a')") == ["Key_Cnt", "row_CNT", "v"]


class TestMakeCheck:
    def test_requires_purpose_sql_and_result(self, dossier):
        one = [_table(["x"], [[1]])]
        with pytest.raises(ovc.CheckError, match="目的"):
            ovc.make_check(dossier, "", "SELECT 1", one)
        with pytest.raises(ovc.CheckError, match="SQL"):
            ovc.make_check(dossier, "目的", "", one)
        with pytest.raises(ovc.CheckError, match="结果为空"):
            ovc.make_check(dossier, "目的", "SELECT 1", [])

    def test_fields_by_name_or_id_optional_and_entry_shape(self, dossier):
        entry = ovc.make_check(dossier, "粒度", "SELECT …", [_table(["key_cnt", "row_cnt"], [["400", "400"]])],
                               fields=["cust_id", "F128"], kind="唯一性", claim="key_cnt = row_cnt")
        assert entry == {"type": "check", "check_kind": "唯一性", "fields": ["F001", "F128"], "purpose": "粒度",
                         "scope": "", "sql": "SELECT …", "claim": "key_cnt = row_cnt",
                         "columns": ["key_cnt", "row_cnt"], "rows": [["400", "400"]], "note": "",
                         "logged_at": entry["logged_at"]}
        bare = ovc.make_check(dossier, "留证", "SELECT …", [_table(["n"], [[1]])])
        assert bare["fields"] == [] and bare["claim"] == "" and bare["check_kind"] == ""
        with pytest.raises(ovc.CheckError, match="不存在"):
            ovc.make_check(dossier, "x", "SELECT …", [_table(["n"], [[1]])], fields=["F999"])

    def test_claim_columns_must_be_in_the_result(self, dossier):
        with pytest.raises(ovc.CheckError, match="列 \\['key_cnt', 'row_cnt'\\] 不在结果里"):
            ovc.make_check(dossier, "粒度", "SELECT …", [_table(["n"], [[1]])], claim="key_cnt = row_cnt")
        with pytest.raises(ovc.CheckError, match="写法认不出"):
            ovc.make_check(dossier, "粒度", "SELECT …", [_table(["n"], [[1]])], claim="n = = 1")
        two = [_table(["n"], [[1]]), _table(["m"], [[2]])]
        assert "只对第一张判" in ovc.make_check(dossier, "x", "SELECT …", two)["note"]

    def test_statement_results_are_matched_by_statement_id(self, tmp_path):
        """画像不再并成一行：一条语句一条记录，文件名里的编号对上脚本里的语句。"""
        entry = ovc.make_statement_result("s001", [_table(["row_cnt"], [["400"]]), _table(["n"], [[1]])], "fp1")
        assert entry["type"] == "statement" and entry["sid"] == "S001" and entry["fingerprint"] == "fp1"
        assert entry["columns"] == ["row_cnt"] and entry["rows"] == [["400"]] and "只记第一张" in entry["note"]
        with pytest.raises(ovc.CheckError, match="没有解析到任何表"):
            ovc.make_statement_result("S001", [])
        script = {"statements": [{"id": "S001"}, {"id": "S002"}]}
        by_sid, unknown = ovc.match_result_files([tmp_path / "S001.txt", tmp_path / "02_S002_columns.txt", tmp_path / "r1.txt"], script)
        assert [p.name for p in by_sid["S001"]] == ["S001.txt"] and [p.name for p in by_sid["S002"]] == ["02_S002_columns.txt"]
        assert [p.name for p in unknown] == ["r1.txt"]
        assert ovc.statement_fingerprint("S001", "SELECT 1") == ovc.statement_fingerprint("S001", "SELECT  1")
        assert ovc.statement_fingerprint("S001", "SELECT 1") != ovc.statement_fingerprint("S002", "SELECT 1")


class TestJudge:
    def test_every_model_check_is_judged_by_its_own_claim(self, asset_dir):
        d, _, _ = _checked(asset_dir)
        checks = d["data_evidence"]["checks"]
        assert [c["id"] for c in checks] == [f"C{n:03d}" for n in range(1, len(MODEL_CHECKS) + 1)]
        assert [c["check_kind"] for c in checks] == [c["kind"] for c in MODEL_CHECKS]
        # C002 证件号唯一不成立（企业客户没有证件号）；C004 客户等级按分档规则重算不成立（合成数据故意埋的矛盾）；C006 联系电话非空不成立
        assert [c["holds"] for c in checks] == [True, False, True, False, True, False, True, True, True, True, None]
        assert d["data_evidence"]["errors"] == []
        assert checks[0]["claim"] == "key_cnt = row_cnt" and checks[0]["columns"] == ["key_cnt", "row_cnt"]
        assert checks[-1]["claim"] == "" and checks[-1]["note"] == ""                # 只留证，不判

    def test_profile_facts_per_column(self, asset_dir):
        d, _, _ = _checked(asset_dir)
        de = d["data_evidence"]
        prof = de["profile"]
        assert prof["rows"] == 400 and prof["missing_metrics"] == [] and prof["pending"] == []
        assert (prof["total"], prof["done"], prof["skipped"], prof["ask"], prof["check"]) == (20, 20, 0, 2, 1)   # 全景 20 + 第二档 2 + 标准检查 1
        assert prof["complete"] is True and prof["completion"] == 1.0 and prof["columns_profiled"] == 854
        assert {r["status"] for r in prof["statements"]} == {"logged"} and len(prof["statements"]) == 23
        assert [(s["id"], len(s["text"]) > 0) for s in de["surprises"]] and len({s["id"] for s in de["surprises"]}) == len(de["surprises"])
        assert de["rows"] == 400 and len(de["fields"]) == 132 and sorted(de["statements"]) == [f"S{i:03d}" for i in range(1, 24)]
        f001 = de["fields"]["F001"]
        assert {"notnull": 400, "distinct": 100, "null_rate": 0.0, "len_min": 6, "len_avg": 6, "len_max": 6, "blank": 0,
                "shape": "id"}.items() <= f001.items()                 # 字符串列看长度，不取字母序的最大值
        f126 = de["fields"]["F126"]
        assert {"min": 12196, "max": 606378, "zero": 0, "neg": 0, "shape": "measure"}.items() <= f126.items()
        assert de["fields"]["F128"]["min"] == "2026-12-15" and de["fields"]["F128"]["shape"] == "time"
        assert de["fields"]["F124"]["null_rate"] == 0.09 and de["fields"]["F125"]["shape"] == "measure"   # 账户数 1–9：聚合出来的数是度量
        by_name = {f["name"]: de["fields"][f["id"]]["shape"] for f in d["fields"]}
        assert by_name["cust_type"] == "enum" and by_name["cust_lvl"] == "enum" and by_name["etl_cycle"] == "constant"
        assert by_name["is_hold_dep"] == "enum" and by_name["cert_no"] == "id" and "all_null" not in by_name.values()
        flags = ovc.field_flags(d)
        by = {f["name"]: flags.get(f["id"]) for f in d["fields"]}
        assert by["etl_cycle"] == "constant" and by["del_flag"] == "constant" and by["region_lvl"] == "constant"
        assert by["cust_type"] == "binary" and by["is_hold_dep"] == "binary"

    def test_missing_metrics_are_named_not_dropped(self, dossier):
        """内网实测：结果被截断，画像悄悄丢了一截。现在按别名对账，缺哪个点哪个。"""
        script = ovc.build_profile_script(dossier)
        dossier["profile_script"] = script
        rows_stmt, cols_stmt = script["statements"][0], script["statements"][1]
        text = "row_cnt\n400\n"
        cut = ",".join(cols_stmt["metrics"][:3]) + "\n" + ",".join(["400"] * 3) + "\n"      # 这一条只剩前 3 个指标
        entries = [ovc.make_statement_result(rows_stmt["id"], ovc.parse_result_text(text), rows_stmt["fingerprint"]),
                   ovc.make_statement_result(cols_stmt["id"], ovc.parse_result_text(cut), cols_stmt["fingerprint"])]
        de = ovc.judge(dossier, entries)
        assert de["rows"] == 400 and de["profile"]["missing_metrics"] == cols_stmt["metrics"][3:]
        assert de["profile"]["done"] == 2 and de["profile"]["pending"] == [s["id"] for s in script["statements"][2:]]
        assert de["profile"]["complete"] is False and de["profile"]["completion"] == round(2 / 11, 4)

    def test_result_of_a_statement_that_changed_is_asked_to_rerun(self, dossier):
        script = ovc.build_profile_script(dossier)
        dossier["profile_script"] = script
        s = script["statements"][0]
        stale = dict(type="statement", sid=s["id"], fingerprint="0000", columns=["row_cnt"], rows=[["400"]])
        de = ovc.judge(dossier, [stale])
        assert de["rows"] is None and de["statements"] == {}
        assert de["errors"] == [{"id": s["id"], "error": f"{s['id']} 的结果对不上当前语句（画像脚本重新生成过）：重新执行 profile/ 下这一条再记"}]

    def test_bad_entries_are_isolated_and_results_from_text_or_db_agree(self, dossier, con):
        good = ovc.make_check(dossier, "行数", f"SELECT COUNT(*) AS row_cnt FROM {T}",
                              [run_sql(con, f"SELECT COUNT(*) AS row_cnt FROM {T}")], claim="row_cnt > 0")
        undecidable = dict(good, columns=["nothing"], rows=[["x"]], claim="nothing > 1")
        hand = {"type": "check", "purpose": "手写进日志的记录", "sql": "…", "claim": "a = 1", "columns": ["a"],
                "rows": [], "fields": []}
        broken = {"type": "profile", "rows": []}                                    # 旧版的整段画像记录
        entries = [good, undecidable, broken, hand]
        de = ovc.judge(dossier, entries)
        assert de["checks"][0]["holds"] is True and de["checks"][0]["id"] == "C001"
        assert de["checks"][1]["holds"] is None and "数与字符串" in de["checks"][1]["note"]     # 算不动：判不了，说清原因，不是不成立
        assert de["checks"][2]["id"] == "C004" and de["checks"][2]["holds"] is None      # 坏记录不拖垮整体（坏记录自己占一个号）
        assert [e["id"] for e in de["errors"]] == ["C003"] and "按语句编号" in de["errors"][0]["error"]
        again = ovc.judge(dossier, list(reversed(entries)))                               # 编号按内容派生：换个顺序记，编号不变
        by_key = {(c["purpose"], c["claim"]): c["id"] for c in again["checks"]}
        assert [by_key[(c["purpose"], c["claim"])] for c in de["checks"]] == [c["id"] for c in de["checks"]]
        text = ovc.make_check(dossier, "行数", "…", ovc.parse_result_text("row_cnt\n400\n"), claim="row_cnt > 0")
        ovc.judge(dossier, [text])
        assert dossier["data_evidence"]["checks"][0]["holds"] is True            # 文本来的结果一样能判

    def test_latest_result_wins_and_judging_is_idempotent(self, dossier):
        script = ovc.build_profile_script(dossier)
        dossier["profile_script"] = script
        rows_stmt, cols_stmt = script["statements"][0], script["statements"][1]
        first = [ovc.make_statement_result(rows_stmt["id"], [_table(["row_cnt"], [["400"]])], rows_stmt["fingerprint"]),
                 ovc.make_statement_result(cols_stmt["id"], [_table(cols_stmt["metrics"][:1], [["400"]])], cols_stmt["fingerprint"])]
        second = [ovc.make_statement_result(rows_stmt["id"], [_table(["row_cnt"], [["100"]])], rows_stmt["fingerprint"]),
                  ovc.make_statement_result(cols_stmt["id"], [_table(cols_stmt["metrics"][:1], [["100"]])], cols_stmt["fingerprint"])]
        ovc.judge(dossier, first + second)
        assert dossier["data_evidence"]["rows"] == 100 and dossier["data_evidence"]["fields"]["F001"]["notnull"] == 100
        d, _, entries = _checked(make_asset_dir())
        before = d["data_evidence"]
        ovc.judge(d, entries)
        assert d["data_evidence"] == before

    def test_no_evidence_before_any_record(self, dossier):
        assert ovc.judge(dossier, []) == EMPTY and dossier["data_evidence"] == EMPTY


class TestSupportQueries:
    def test_holds_on_and_cited_ids(self, asset_dir):
        d, _, _ = _checked(asset_dir)
        assert ovc.holds_on(d, ["F001", "F128"]) is True and ovc.holds_on(d, ["F001"]) is False
        assert ovc.holds_on(d, ["F124"]) is False                                   # 联系电话非空：不成立
        assert ovc.holds_on(d, []) is False
        assert ovc.cited_ids(["C003：实际取值", "见 C005", "C005 再次出现", "C1234 不是编号", 7]) == ["C003", "C005"]
        assert ovc.cited_ids("C001") == ["C001"] and ovc.cited_ids(None) == []

    def test_actual_values_from_single_column_checks(self, asset_dir):
        d, _, _ = _checked(asset_dir)
        assert sorted(ovc.actual_values(d, _fid(d, "cust_lvl"))) == ["A", "B", "C", "D"]
        assert ovc.actual_values(d, _fid(d, "cust_type_name")) == ["个人", "企业"]    # 来自画像频次表，按次数降序
        assert ovc.actual_values(d, _fid(d, "tot_bal")) == []                          # 重算比对的 diff_cnt 不是取值
        assert ovc.actual_values(d, _fid(d, "cust_name")) == []

    def test_grain_status(self, dossier):
        assert ovc.grain_status(dossier, ["F001", "F128"]) == {"done": False, "holds": None, "check_id": None}
        assert ovc.grain_status(dossier, []) == {"done": False, "holds": None, "check_id": None}
        entry = ovc.make_check(dossier, "粒度", "…", [_table(["key_cnt", "row_cnt"], [["400", "400"]])],
                               fields=["cust_id", "data_date"], claim="key_cnt = row_cnt")
        ovc.judge(dossier, [entry])
        assert ovc.grain_status(dossier, ["F001", "F128"]) == {"done": True, "holds": True, "check_id": "C001"}
        # 不带主张的记录不算验证；针对别的列的检查也不算
        loose = ovc.make_check(dossier, "留证", "…", [_table(["key_cnt"], [["400"]])], fields=["cust_id", "data_date"])
        ovc.judge(dossier, [loose])
        assert ovc.grain_status(dossier, ["F001", "F128"])["done"] is False
        other = ovc.make_check(dossier, "别的列", "…", [_table(["key_cnt"], [["1"]])], fields=["cert_no"], claim="key_cnt = 1")
        ovc.judge(dossier, [other])
        assert ovc.grain_status(dossier, ["F001", "F128"])["done"] is False


class TestTieredProfile:
    """画像分两档：必做的一档（粒度键、取值、函数依赖、互斥、码值↔名称）+ 按问题出题的一档（--stage ask）。"""

    def test_tier_one_is_small_and_ids_never_move(self, dossier, con):
        first = ovc.build_profile_script(dossier)
        assert [s["kind"] for s in first["statements"]] == ["rows"] + ["columns"] * 7 + ["key"] * 3   # 第一步 DDL 就能定；没有它的结果：出不了第二步
        run_profile(dossier, con, manual=reference_manual(dossier))
        script = dossier["profile_script"]
        kinds = [s["kind"] for s in script["statements"]]
        assert {"freq", "map", "fd", "mutex", "key", "check"} <= set(kinds)
        assert not {"quant", "time", "drill", "nullby"} & set(kinds)                        # 分位、条件非空这些问到了才出
        assert kinds.count("fd") == 5 and kinds.count("freq") == 2 and kinds.count("key") == 3
        ids = [s["id"] for s in script["statements"]]
        assert ids == [f"S{i:03d}" for i in range(1, len(ids) + 1)]                     # 编号按第一次出现的顺序派
        assert len(script["statements"]) == 21                                            # 比铺开时（44 条）少一半
        assert [s["id"] for s in ovc.build_profile_script(dossier, manual=reference_manual(dossier))["statements"]] == ids
        ovc.ensure_readonly(script)
        sizes = [len(to_json(run_sql(con, s["sql"]))) for s in script["statements"]]
        assert max(sizes) < 6000 and sum(sizes) < 45000                                  # 每条结果都小：经得起模型手工转存

    def test_facts_answer_the_four_layers(self, asset_dir):
        d, _, _ = _checked(asset_dir)
        f = d["data_evidence"]["facts"]
        nm = _fid
        assert f["nullby"][nm(d, "cert_no")][nm(d, "cust_type")] == [                     # L1 存在性：空值跟着客户类型走（问出来的）
            {"v": "C", "n": 199, "nn": 0, "null_rate": 1.0}, {"v": "P", "n": 201, "nn": 201, "null_rate": 0.0}]
        assert any({a, b} == {nm(d, "first_txn_date"), nm(d, "last_txn_date")} for a, b, _ in f["co_null"])   # 绑死
        assert [v["v"] for v in f["freq"][nm(d, "cust_type")]["values"]] == ["P", "C"]         # L2 分布：取值
        assert d["data_evidence"]["fields"][nm(d, "tot_bal")]["avg"] == 309296.775            # 度量的均值在第一轮
        assert f["map"][f"{nm(d, 'cust_type')}>{nm(d, 'cust_type_name')}"]["fd_ab"] is True   # L3 语义：码值 ↔ 名称
        assert f["map"][f"{nm(d, 'region_id')}>{nm(d, 'region_name')}"]["violations"] == [
            {"code": "R03", "labels": ["区域03", "区域03（旧）"]}]
        assert f["fd"][nm(d, "cust_type")][nm(d, "cust_type_name")]["holds"] is True          # L4 关系：函数依赖
        assert f["fd"][nm(d, "cust_lvl")][nm(d, "cust_type_name")]["holds"] is False
        assert nm(d, "cust_name") in f["fd"][nm(d, "cust_id")] and f["fd"][nm(d, "cust_id")][nm(d, "cust_name")]["holds"]  # 粒度键的一列解释了属性
        assert f["key"]["unique"] is True and f["key"]["per_partition"]["ok"] is True
        assert f["key"]["drop"] == {nm(d, "cust_id"): False, nm(d, "data_date"): False}
        assert "quant" not in f or f["quant"] == {}                                        # 分位没问就没有

    def test_asks_generate_statements_on_demand(self, dossier, con):
        run_profile(dossier, con, manual=reference_manual(dossier))
        before = len(dossier["profile_script"]["statements"])
        assert ovc.ask_statements(dossier, "dws.dwb_cust_asset_d", "") == []                # 没问就没有
        with pytest.raises(ovc.CheckError, match="不是时有时无的列"):
            ovc.normalize_ask(dossier, "null_of", ["cust_name"])
        with pytest.raises(ovc.CheckError, match="要给两列"):
            ovc.normalize_ask(dossier, "pair", ["cust_type"])
        asks = [ovc.normalize_ask(dossier, "dist_of", ["tot_bal"]),
                ovc.normalize_ask(dossier, "implies", ["is_risk_cust"]),
                ovc.normalize_ask(dossier, "pair", ["cust_lvl", "cust_type_name"])]
        dossier["asks"] = asks
        dossier["profile_script"] = script = ovc.build_profile_script(dossier, manual=reference_manual(dossier))
        new = [s for s in script["statements"] if s["kind"] in ("quant", "implies", "pair")]
        assert len(new) == 3 and all(s["id"].startswith("S0") for s in new)
        assert [s["id"] for s in script["statements"] if s["id"] <= f"S{before:03d}"] == [f"S{i:03d}" for i in range(1, before + 1)]
        entries = [ovc.make_statement_result(s["id"], ovc.parse_result_text(to_json(run_sql(con, s["sql"]))), s["fingerprint"]) for s in new]
        ovc.judge(dossier, entries)
        f = dossier["data_evidence"]["facts"]
        q = f["quant"][_fid(dossier, "tot_bal")]
        assert q["p01"] <= q["p50"] <= q["p99"] and q["n"] == 400
        assert set(f["implies"][_fid(dossier, "is_risk_cust")]) == {x["id"] for x in dossier["fields"] if x.get("role") == "label"} - {_fid(dossier, "is_risk_cust")}
        pair = f["pair"][f"{_fid(dossier, 'cust_lvl')}>{_fid(dossier, 'cust_type_name')}"]
        assert pair["fd_ab"] is False and len(pair["rows"]) == 8

    def test_report_names_surprises_questions_and_facts(self, asset_dir):
        d, _, _ = _checked(asset_dir)
        r = ovc.render_profile_report(d)
        for text in ("## 意外清单", "## 留给你的问题", "cert_no 的空值跟着 cust_type 走：cust_type=C 时 100% 为空",
                     "cust_type=C 时 100% 为空", "R03 对应 ['区域03', '区域03（旧）']", "overdue_loa_bal 有负数 8 行", "同进同出",
                     "## 粒度键分析", "范围内去重 400 / 行数 400 → 唯一", "cust_type → cust_type_name（一对一）：P=个人",
                     "contact_phone 的空值率 9%——空是什么意思？它跟着谁走？（--stage ask --null-of contact_phone",
                     "## 第二档（问到了才出题）", "cust_id → region_id, cust_name, cert_no",
                     "| cert_no | 证件号码 | 标识 | 标识：去重 95｜长度 10–10｜空值 49.8% |",
                     "| tot_bal | 总余额 | 度量 | 度量：去重 397｜最小 12,196｜最大 606,378｜均值 309,296.78｜负数 0｜零值 0 |"):
            assert text in r, text
        assert r.count("--implies") == 2                                                 # 标签之间谁推出谁：一个问题，不是每个标签问一遍
        assert r == (EXPECTED / "profile_report.md").read_text(encoding="utf-8")
        m = reference_manual(d, with_data=True)
        m["metrics"]["enums"][1]["values"] = [{"value": "A", "label": "A"}]
        assert "说明书说 cust_lvl 的取值是 ['A']，数据里还有 D（101 行）" in ovc.render_profile_report(d, m)

    def test_standard_check_follows_the_manual_and_merges_with_the_models_own(self, dossier, con):
        m = reference_manual(dossier)
        dossier["profile_script"] = ovc.build_profile_script(dossier, manual=m)
        std = [s for s in dossier["profile_script"]["statements"] if s["kind"] == "check"]
        assert len(std) == 1 and std[0]["claim"] == "key_cnt = row_cnt" and "DISTINCT cust_id, data_date" in std[0]["sql"]
        entries = [ovc.make_statement_result(std[0]["id"], ovc.parse_result_text(to_json(run_sql(con, std[0]["sql"]))), std[0]["fingerprint"])]
        ovc.judge(dossier, entries)
        assert [(c["id"], c["holds"], c.get("standard"), c["claim_type"]) for c in dossier["data_evidence"]["checks"]] == [("C001", True, True, "identity")]
        model = ovc.make_check(dossier, "每个客户每个日期一行吗", MODEL_CHECKS[0]["sql"], [run_sql(con, MODEL_CHECKS[0]["sql"])],
                               fields=MODEL_CHECKS[0]["fields"], claim="key_cnt = row_cnt")
        ovc.judge(dossier, entries + [model])                       # 模型自己又记了同一笔：SQL 和主张一样，就是同一笔
        checks = dossier["data_evidence"]["checks"]
        assert len(checks) == 1 and checks[0]["id"] == "C001" and checks[0]["purpose"] == "每个客户每个日期一行吗"
        m["row"]["unique_key"] = False                               # 声明了没有唯一键：主张写成"确实重复"
        assert [s["claim"] for s in ovc.build_profile_script(dossier, manual=m)["statements"] if s["kind"] == "check"] == ["key_cnt < row_cnt"]
        assert ovc.grain_status(dossier, m["row"]["grain_fields"])["holds"] is True

    def test_json_results_are_the_primary_path(self, con, tmp_path):
        """dbkit 的 JSON 原样存盘：带类型、不怕多行文本；ok=false 记错；count 和行数不等 = 截断，不当证据。"""
        doc = {"ok": True, "data": [{"cust_id": "C1", "n": 3, "amt": 1.5, "flag": True, "note": 'a,b\n"x"', "empty": None}],
               "columns": ["cust_id", "n", "amt", "flag", "note", "empty"], "count": 1, "conn": "x", "elapsed_ms": 12}
        table = ovc.parse_result_text(json.dumps(doc, ensure_ascii=False))[0]
        assert table == {"columns": doc["columns"], "rows": [["C1", 3, 1.5, True, 'a,b\n"x"', None]]}
        assert ovc.evaluate_claim("flag = true and amt > 1 and empty is null", table) is True
        assert ovc.parse_result_text('{"ok": true, "data": [{"a": 1}, {"a": 2}], "count": 5}') == [
            {"columns": ["a"], "rows": [[1], [2]], "truncated": 5}]
        assert ovc.parse_result_text('{"ok": false, "error": "relation does not exist"}') == [
            {"columns": [], "rows": [], "error": "relation does not exist"}]
        assert ovc.parse_result_text('[{"v": "a", "n": 1}, {"v": "b", "n": 2}]')[0]["rows"] == [["a", 1], ["b", 2]]
        assert ovc.parse_result_text("a,b\n1,\"x\ny\"\n")[0]["rows"] == [["1", "x\ny"]]        # 认不出 JSON 才退回文本
        d = ov.load_dossier(make_asset_dir(), with_data=False)
        with pytest.raises(ovc.CheckError, match="截断"):
            ovc.make_statement_result("S001", [{"columns": ["a"], "rows": [[1]], "truncated": 5}])
        with pytest.raises(ovc.CheckError, match="dbkit 报错"):
            ovc.make_check(d, "x", "SELECT …", [{"columns": [], "rows": [], "error": "boom"}])
        f = tmp_path / "S001.json"
        f.write_text(json.dumps(doc), encoding="utf-8")
        assert ovc.parse_result_file(f)[0]["rows"][0][2] == 1.5

    def test_claim_types_and_trial_summary(self):
        T = lambda c, r: {"columns": c, "rows": r}
        assert ovc.claim_type("key_cnt = row_cnt") == "identity" and ovc.claim_type("v in ('a', 'b')") == "identity"
        assert ovc.claim_type("distinct(v) <= 10") == "threshold" and ovc.claim_type("max(n) / sum(n) < 0.6 and all(n > 0)") == "threshold"
        assert ovc.claim_type("") == "" and ovc.claim_type("all(v is not null)") == "identity"
        ex = ovc.explain_claim("distinct(v) <= 2", T(["v", "n"], [["a", "5"], ["b", "7"], ["c", "0"]]))
        assert ex["holds"] is False and ex["claim_type"] == "threshold" and ex["actual"] == ["distinct(v) 实际 3"]
        assert ovc.summarize_table(T(["v", "n", "x"], [["a", 5, None], ["b", 7, 1.5], ["a", 0, 2.5]])) == [
            "行数 3", "v：a 2（67%）、b 1（33%）", "n：最小 0｜最大 7｜均值 4｜去重 3（0×1、5×1、7×1）",
            "x：最小 1.5｜最大 2.5｜均值 2｜去重 2（1.5×1、2.5×1）｜空值 1（33%）"]


class TestLogFile:
    def test_append_and_read(self, tmp_path):
        log = tmp_path / "ontology" / "data_log.jsonl"
        assert ovc.read_log(log) == []
        assert ovc.append_log(log, {"type": "check", "note": "中文"}) == 1
        assert ovc.append_log(log, {"type": "profile"}) == 2
        assert ovc.read_log(log) == [{"type": "check", "note": "中文"}, {"type": "profile"}]

    def test_invalid_line(self, tmp_path):
        log = tmp_path / "data_log.jsonl"
        log.write_text("{not json}\n", encoding="utf-8")
        with pytest.raises(ovc.CheckError, match="第 1 行不是合法 JSON"):
            ovc.read_log(log)


class TestReport:
    def test_report_matches_golden(self, asset_dir):
        d, _, _ = _checked(asset_dir)
        assert ovc.render_verification_report(d, d["data_evidence"] and ["F001", "F128"]) == (EXPECTED / "verification_report.md").read_text(encoding="utf-8")

    def test_report_shows_what_the_data_actually_says(self, asset_dir):
        """内网实测：只给一个"不成立"没有用。现在把实际值 / 不满足的行摆出来，并说明下一步二选一。"""
        d, _, _ = _checked(asset_dir)
        report = ovc.render_verification_report(d, ["F001", "F128"])
        assert "| C004 |" in report and "不成立（diff_cnt=303）" in report                     # 重算不成立：数据实际是多少
        assert "| C002 |" in report and "不成立（key_cnt=205, row_cnt=400）" in report
        assert "| C006 |" in report and "不成立（null_cnt=36）" in report
        assert "## 不成立的检查要有下文" in report and "改说明书" in report and "重查" in report
        # 多行结果按行判：列出不满足的行；带汇总函数：给出各操作数的实际值
        t = _table(["v", "n"], [["a", "5"], ["b", "7"], ["c", "0"]])
        ex = ovc.explain_claim("n > 0", t)
        assert ex["holds"] is False and ex["actual"] == ["v=c, n=0"]
        ex = ovc.explain_claim("max(n) / sum(n) < 0.5", t)
        assert ex["holds"] is False and ex["actual"] == ["max(n) / sum(n) 实际 0.5833333333333334"]
        ex = ovc.explain_claim("n > 0", _table(["v", "n"], [["a", ""], ["b", "1"]]))
        assert ex["holds"] is True and ex["skipped"] == 1 and ex["actual"] == ["参与判断 1 行，1 行的值为空没参与"]
        ex = ovc.explain_claim("a > 1", _table(["a"], [["x"]]))
        assert ex["holds"] is None and "数与字符串" in ex["note"]
        assert "改说明书" in report and "重查" in report
        assert "画像：行数 400｜列指标 854｜全景（必做）20 条：已记 20｜跳过 0｜待跑 0｜完成度 100%（跑完了）" in report
        assert "## 画像的账（每条语句的状态）" in report and "| S001 | P0 行数与粒度键 | 范围内的总行数 | 已记 |  |" in report
        assert "形态：度量 100 · 枚举 19" in report and "恒空列" not in report and "常量列：region_lvl, etl_cycle" in report

    def test_report_before_any_record(self, dossier):
        ovc.judge(dossier, [])
        report = ovc.render_verification_report(dossier, ["F001"])
        assert "- 画像：没记画像" in report and "- 粒度键（cust_id）：未检查" in report
        assert "- 还没有记录任何数据检查" in report and "没有基础画像记录" in report
