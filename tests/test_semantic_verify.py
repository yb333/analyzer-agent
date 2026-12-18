"""数据验证（semantic_verify）测试。

剖析脚本在 sqlite 假库上真实执行（合成数据，见 _sqlite_sim），验证：
- 脚本形态：只读、单条 SELECT、分块覆盖全字段、粒度与分类语句、方言与范围
- 回填与判读：行数、粒度成立/否证、属性形态、分类取值与逻辑声明对比、引用完整性
- 必验门：剖析 + 粒度都拿到才算已验证；部分结果、失败语句的处理

运行:
    pytest tests/test_semantic_verify.py -v
"""

import copy
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANALYZER_REF = PROJECT_ROOT / "dws-pipeline-analyzer" / "references"
SEM_FIX = PROJECT_ROOT / "tests" / "fixtures" / "semantic"
sys.path.insert(0, str(ANALYZER_REF))
sys.path.insert(0, str(SEM_FIX))

import semantic_verify as sv  # noqa: E402
from _golden import build_pack  # noqa: E402
from _sqlite_sim import make_db, run_script  # noqa: E402


@pytest.fixture
def pack():
    return build_pack()


@pytest.fixture
def con():
    return make_db()


def _verified_pack(dup=False):
    p = build_pack()
    c = make_db(dup=dup)
    sv.merge_results(p, run_script(c, sv.build_profile_script(p, dialect="sqlite")))
    return p, c


class TestProfileScript:
    def test_rows_then_column_chunks_cover_every_field_once(self, pack):
        script = sv.build_profile_script(pack)
        kinds = [s["kind"] for s in script["statements"]]
        assert kinds[0] == "rows" and kinds.count("columns") == 7      # 132 列 / 每块 20
        covered = [i for s in script["statements"] if s["kind"] == "columns" for i in s["field_ids"]]
        assert covered == [f["id"] for f in pack["fields"]]

    def test_grain_and_category_statements(self, pack):
        script = sv.build_profile_script(pack)
        grain = [s for s in script["statements"] if s["kind"] == "grain"]
        assert [g["id"] for g in grain] == ["K001", "K002", "K003"]
        assert "SELECT DISTINCT cust_id, data_date" in grain[0]["sql"]
        tops = [s for s in script["statements"] if s["kind"] == "top_values"]
        assert {t["id"] for t in tops} == {f"T{i:03d}" for i in range(1, len(tops) + 1)}
        assert all("GROUP BY" in t["sql"] and "ORDER BY n DESC" in t["sql"] for t in tops)

    def test_readonly_and_single_statement(self, pack):
        sv.ensure_readonly(sv.build_profile_script(pack))
        sv.ensure_readonly(sv.build_targeted_script(pack))
        bad = {"statements": [{"id": "X", "sql": "DELETE FROM t"}]}
        with pytest.raises(ValueError):
            sv.ensure_readonly(bad)
        bad2 = {"statements": [{"id": "X", "sql": "SELECT 1; DROP TABLE t"}]}
        with pytest.raises(ValueError):
            sv.ensure_readonly(bad2)

    def test_dialect_and_scope(self, pack):
        dws = sv.build_profile_script(pack, scope="data_date = '2026-12-18'")
        oracle = sv.build_profile_script(pack, dialect="oracle")
        top_dws = next(s for s in dws["statements"] if s["kind"] == "top_values")
        top_ora = next(s for s in oracle["statements"] if s["kind"] == "top_values")
        assert top_dws["sql"].rstrip().endswith("LIMIT 10")
        assert top_ora["sql"].rstrip().endswith("FETCH FIRST 10 ROWS ONLY")
        for s in dws["statements"]:
            assert "WHERE data_date = '2026-12-18'" in s["sql"]
        assert dws["dialect"] == "dws" and dws["scope"].startswith("data_date")

    def test_sql_render_and_results_template(self, pack):
        script = sv.build_profile_script(pack)
        sql = sv.render_script_sql(script)
        assert sql.startswith("-- profile 脚本：dws.dwb_cust_asset_d")
        for s in script["statements"]:
            assert f"-- [{s['id']}]" in sql
        tpl = sv.render_results_template(script)
        assert set(tpl["statements"]) == {s["id"] for s in script["statements"]}
        assert all(v["status"] == "pending" and v["rows"] == [] for v in tpl["statements"].values())


class TestMergeOnSqlite:
    def test_every_statement_executes(self, pack, con):
        results = run_script(con, sv.build_profile_script(pack, dialect="sqlite"))
        bad = {k: v["error"] for k, v in results["statements"].items() if v["status"] != "ok"}
        assert not bad, bad

    def test_rows_and_grain(self):
        p, _ = _verified_pack()
        de = p["data_evidence"]
        assert de["rows"] == 400
        by_names = {tuple(g["names"]): g for g in de["grain"]}
        assert by_names[("cust_id", "data_date")]["unique"] is True
        assert by_names[("cert_no", "data_date")]["unique"] is True
        assert by_names[("region_id",)] == {"candidate": 2, "names": ["region_id"], "key_cnt": 7.0,
                                            "unique": False}

    def test_mandatory_verified(self):
        p, _ = _verified_pack()
        ms = sv.mandatory_status(p)
        assert ms == {"profile": True, "grain": True, "grain_items": [
            {"names": ["cust_id", "data_date"], "done": True, "unique": True},
            {"names": ["cert_no", "data_date"], "done": True, "unique": True},
            {"names": ["region_id"], "done": True, "unique": False}], "verified": True}

    def test_duplicate_keys_refute_declared_grain(self):
        """数据否证：声明的主键在数据里重复——粒度检查给出『不成立』。"""
        p, _ = _verified_pack(dup=True)
        g = {tuple(x["names"]): x for x in p["data_evidence"]["grain"]}
        assert g[("cust_id", "data_date")]["unique"] is False
        assert g[("cust_id", "data_date")]["key_cnt"] == 400 and p["data_evidence"]["rows"] == 402
        assert "不成立（有重复）" in sv.render_verification_report(p)
        assert sv.mandatory_status(p)["verified"] is True      # 拿到了数据，结论是否证

    def test_field_flags(self):
        p, _ = _verified_pack()
        flags = sv.field_flags(p)
        by = {f["name"]: flags.get(f["id"]) for f in p["fields"]}
        assert by["etl_cycle"] == "constant" and by["data_src"] == "constant" and by["del_flag"] == "constant"
        assert by["cust_type"] == "binary" and by["is_hold_dep"] == "binary"
        assert by["cust_lvl"] not in ("constant", "binary", "all_null")
        assert "all_null" not in flags.values()
        fe = p["data_evidence"]["fields"]
        assert all(0 <= v.get("null_rate", 0) <= 1 for v in fe.values())

    def test_top_values_and_declared_labels(self):
        p, _ = _verified_pack()
        by = {f["name"]: f["id"] for f in p["fields"]}
        tv = p["data_evidence"]["fields"][by["cust_type_name"]]["top_values"]
        assert {v["value"] for v in tv} == {"个人", "企业"} and sum(v["count"] for v in tv) == 400
        report = sv.render_verification_report(p)
        assert "逻辑里结果取值 ['个人', '企业', '未知']（判断列 cust_type）" in report
        assert "未见 ['未知']" in report
        assert "is_risk_cust：Y×" in report or "is_risk_cust：N×" in report

    def test_merge_is_idempotent(self, pack, con):
        results = run_script(con, sv.build_profile_script(pack, dialect="sqlite"))
        sv.merge_results(pack, results)
        sv.merge_results(pack, results)
        assert len(pack["data_evidence"]["grain"]) == 3
        assert len(pack["data_evidence"]["fields"]) == 132

    def test_errors_and_pending(self, pack, con):
        results = run_script(con, sv.build_profile_script(pack, dialect="sqlite"))
        results["statements"]["S001"] = {"status": "error", "error": "connection lost",
                                         "columns": [], "rows": []}
        results["statements"]["K001"] = {"status": "pending", "error": "", "columns": [], "rows": []}
        de = sv.merge_results(pack, results)
        assert de["rows"] is None and de["errors"] == [{
            "script_id": "profile_dwb_cust_asset_d", "statement": "S001", "error": "connection lost"}]
        assert all(g["unique"] is None for g in de["grain"])      # 行数拿不到，粒度判不了
        assert sv.mandatory_status(pack)["verified"] is False
        assert "S001：connection lost" in sv.render_verification_report(pack)

    def test_partial_profile_not_verified(self, pack, con):
        results = run_script(con, sv.build_profile_script(pack, dialect="sqlite"))
        results["statements"].pop("S004")
        sv.merge_results(pack, results)
        ms = sv.mandatory_status(pack)
        assert ms["profile"] is False and ms["grain"] is True and ms["verified"] is False


class TestTargeted:
    def test_statements_and_skip(self, pack):
        script = sv.build_targeted_script(pack)
        assert [s["id"] for s in script["statements"]] == ["R001", "R001b", "R002", "R002b"]
        assert script["statements"][0]["field_id"] == "F001" and script["skipped"] == []
        sql = script["statements"][0]["sql"]
        assert "LEFT JOIN ods.ods_cust_info_di r ON t.cust_id = r.cust_id" in sql
        assert sql.rstrip().endswith("WHERE r.cust_id IS NULL")
        assert "COUNT(DISTINCT region_id) AS ref_key_distinct" in script["statements"][3]["sql"]

    def test_scope_wraps_target_side(self, pack):
        s = sv.build_targeted_script(pack, scope="data_date = '2026-12-18'")["statements"][0]["sql"]
        assert "SELECT cust_id FROM dws.dwb_cust_asset_d WHERE data_date = '2026-12-18') t" in s

    def test_tmp_reference_skipped(self, pack):
        p = copy.deepcopy(pack)
        p["relations"][1]["right"]["table"] = "dws.tmp_x"       # 被引用方是临时表
        p["relations"][1]["left"]["table"] = "dws.tmp_y"
        script = sv.build_targeted_script(p)
        assert all(s["id"].startswith("R001") for s in script["statements"])
        assert "临时表" in script["skipped"][0]["reason"]
        assert "[跳过]" in sv.render_script_sql(script)

    def test_merge_targeted(self, pack, con):
        sv.merge_results(pack, run_script(con, sv.build_profile_script(pack, dialect="sqlite")))
        sv.merge_results(pack, run_script(con, sv.build_targeted_script(pack, dialect="sqlite")))
        rels = {r["id"]: r for r in pack["data_evidence"]["relations"]}
        assert rels["R001"]["field_id"] == "F001" and rels["R001"]["orphan_cnt"] == 0
        assert rels["R001"]["ref_key_unique"] is True and rels["R002"]["ref_key_unique"] is True
        assert rels["R002"]["ref"] == "ods.dim_region.region_id"
        assert pack["data_evidence"]["script_ids"] == ["profile_dwb_cust_asset_d",
                                                       "targeted_dwb_cust_asset_d"]


class TestReport:
    def test_sections_and_formatting(self):
        p, _ = _verified_pack()
        report = sv.render_verification_report(p)
        for head in ("## 粒度", "## 属性形态（按数据）", "## 分类取值（实际）", "## 引用完整性"):
            assert head in report, head
        assert "行数：400" in report and "400.0" not in report
        assert "去重后 400 行 / 总 400 行 → 成立（唯一）" in report
        assert "常量列（取值只有一个）：region_lvl, etl_cycle, etl_time, data_src, del_flag" in report
        # 度量列取值不重复不算身份：单列唯一那一行里不能出现度量列
        for ln in (x for x in report.splitlines() if x.startswith("- 单列唯一")):
            assert "dep_" not in ln and "wea_" not in ln and "acct_cnt" not in ln
        assert "**已验证**" in report

    def test_report_before_any_data(self, pack):
        report = sv.render_verification_report(pack)
        assert "未取到" in report and "**未验证**" in report and "尚无列画像结果" in report
