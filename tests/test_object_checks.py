"""对象级的数据检查（object_checks，对象本体技能 dws-object-ontology）测试。

与资产级是同一套办法：模型写 SQL、写一句主张，工具按结果算真假。这里锁住：
    与资产级同源   结果解析、主张求值、日志读写、语句结果按编号记的代码是从资产级原样拷贝的——两份必须逐字一致（守卫）
    指向检查脚本   按模型里写的指向起草：一个对象一条语句、每组指向一行（行数 / 非空值 / 去重 / 能在主表找到 / 匹配率）；
                  两边各自先过滤再左连接，主表那一边去重；编号只增不减（SQL 没变的沿用旧编号）；只读
    记账与重判     语句结果按编号记，每个指向一行带 identity / holds；记结果时带的主张优先；语句变了旧结果作废（stale）；
                  模型自己的检查按内容派编号 O001…；坏记录隔离，不影响其余
    报告           指向检查表 + 检查记录 + 没全部匹配的指向 + 对不上的结果
运行:
    pytest tests/test_object_checks.py -v
"""

import ast
import copy
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "dws-asset-ontology" / "references"))

import object_checks as oc  # noqa: E402
import object_model as om  # noqa: E402
import object_view as ov  # noqa: E402
import ontology_checks as ovc  # noqa: E402  # 只在测试里对照，技能之间不 import
sys.path.insert(0, str(PROJECT_ROOT / "tests" / "fixtures" / "ontology"))
sys.path.insert(0, str(PROJECT_ROOT / "tests" / "fixtures" / "object_level"))
import _sync_shared  # noqa: E402
from _opp_sim import DATE, make_db, run_sql, to_json  # noqa: E402
from _reference_model import reference_model  # noqa: E402

SHARED = _sync_shared.SHARED          # 与同步脚本同一份清单：改了资产级的同源定义，先跑 _sync_shared.py
ASSETS = ["DIM_CUSTOMER", "DWB_OPP_APPROVAL_D", "DWB_OPP_FCST_M", "DWB_OPP_INFO_D", "DWB_OPP_PLAN_D"]
INFO, PLAN, FCST, APPL, CUST = "DWB_OPP_INFO_D", "DWB_OPP_PLAN_D", "DWB_OPP_FCST_M", "DWB_OPP_APPROVAL_D", "DIM_CUSTOMER"


def _facts(opp_dir):
    return ov.build_facts(ov.load_assets(opp_dir, dirs=[opp_dir / a for a in ASSETS]))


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


def _statement_entries(script, claims=None):
    """像模型一样：逐条执行、结果按编号记（记结果时想带阈值主张就带）。"""
    con, entries = make_db(), []
    for s in script["statements"]:
        e = oc.make_statement_result(s["id"], oc.parse_result_text(to_json(run_sql(con, s["sql"].replace("<数据日期>", DATE)))), s["fingerprint"])
        if claims and s["key"] in claims:
            e["claim"] = claims[s["key"]]
        entries.append(e)
    return entries


@pytest.fixture(scope="module")
def facts(opp_dir):
    return _facts(opp_dir)


@pytest.fixture(scope="module")
def script(facts):
    """按参考模型的静态版起草的脚本：三个有主表、有指向的对象各一条指向检查，两个没主表但有两级指向的对象各一条弱验证。"""
    model = reference_model(facts)
    return oc.build_profile_script(om.build_network(model, facts, None), facts, None)


class TestSharedWithTheAssetSkill:
    def test_the_copied_part_is_byte_identical_to_the_asset_skill(self):
        """两个技能独立安装、互不 import，主张的写法却只能有一套：同源区间逐字一致，改一处必须两边一起改。"""
        theirs, mine = _top_level_defs(ovc.__file__), _top_level_defs(oc.__file__)
        assert [mine[n] for n in SHARED] == [theirs[n] for n in SHARED]
        assert _sync_shared.object_block(Path(oc.__file__).read_text(encoding="utf-8")) == _sync_shared.shared_block(theirs), \
            "对象级的同源区间和资产级不一致：改了资产级就跑 python3 tests/fixtures/ontology/_sync_shared.py"
        assert "【与资产级同源】" in (PROJECT_ROOT / "dws-object-ontology" / "references" / "object_checks.py").read_text(encoding="utf-8")

    def test_claim_language_is_the_one_the_asset_skill_uses(self):
        assert oc.explain_claim("orphan_cnt = 0", {"columns": ["orphan_cnt"], "rows": [[0]]})["holds"] is True
        assert oc.evaluate_claim("v is null", {"columns": ["v"], "rows": [[None]]}) is True
        assert oc.claim_type("orphan_rate < 0.01") == "threshold" and oc.claim_type("key_cnt = row_cnt") == "identity"
        with pytest.raises(oc.CheckError):
            oc.compile_claim("__import__('os').system('x')")


class TestPointerScript:
    def test_one_statement_per_object_with_pointers_one_row_per_pointer(self, facts, script):
        keys = [s["key"] for s in script["statements"]]
        assert keys == ["机会点", "客户", "审批单", "产品", "客户经理"] and [s["id"] for s in script["statements"]] == ["S001", "S002", "S003", "S004", "S005"]
        s1 = script["statements"][0]
        assert s1["kind"] == "pointers" and s1["asset"] == INFO and s1["claim"] == "all(matched_cnt = notnull_cnt)"
        assert s1["pointers"] == [[PLAN, "opp_id", "opp_id"], [FCST, "opp_id", "opp_id"], [APPL, "opp_id", "opp_id"]]   # 表、列 → 主表的 to 列
        assert s1["sql"].count("UNION ALL") == 2 and s1["sql"].startswith("SELECT 'DWB_OPP_PLAN_D' AS src, 'opp_id' AS col, 'opp_id' AS to_col")
        for col in ("row_cnt", "notnull_cnt", "distinct_cnt", "matched_cnt", "match_rate"):
            assert f"AS {col}" in s1["sql"]
        assert set(s1["where"]) == {INFO, PLAN, FCST, APPL} and s1["where"][INFO] == "WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_info_d)" and s1["casts"] == []
        s4 = script["statements"][3]                                   # 没主表的对象：两两对照的弱验证（产品：机会点表的 prod_code ↔ 审批表的 prod_code）
        assert s4["kind"] == "weak" and s4["claim"] == "all(both_cnt > 0)" and s4["pointers"] == [[INFO, "prod_code", APPL, "prod_code"]]
        assert "AS distinct_a" in s4["sql"] and "AS distinct_b" in s4["sql"] and "AS both_cnt" in s4["sql"] and " IN (SELECT v FROM" in s4["sql"]
        assert script["skipped"] == ["区域（没有主表，只有一组指向：指向检查、弱验证都做不了）"] and script["unfilled"] == []

    def test_each_side_filters_itself_then_left_joins_on_key_and_partition(self, script):
        s2 = script["statements"][1]                       # 客户：主表没有分区列，指向方各自带数据日期
        # 说明书里的占位符 <数据日期> 已经换成各表最新一个分区（没带 --date）；SQL 里没有留占位符
        assert "FROM (SELECT cust_id FROM dws.dwb_opp_info_d WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_info_d)) t" in s2["sql"]
        assert "LEFT JOIN (SELECT DISTINCT cust_id FROM dws.dim_customer) h\n  ON t.cust_id = h.cust_id" in s2["sql"]
        s1 = script["statements"][0]                       # 机会点：两边都是快照表，关联键带上数据日期
        assert ("LEFT JOIN (SELECT DISTINCT opp_id, data_date FROM dws.dwb_opp_info_d WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_info_d)) h\n"
                "  ON t.opp_id = h.opp_id AND t.data_date = h.data_date") in s1["sql"]
        assert all("<数据日期>" not in s["sql"] for s in script["statements"])          # 占位符都换掉了，执行前不用人手改

    def test_statements_run_on_the_fake_db_and_separate_matched_from_orphans(self, script):
        con = make_db()
        s1 = script["statements"][0]
        table = oc.parse_result_text(to_json(run_sql(con, s1["sql"].replace("<数据日期>", DATE))))[0]
        rows = [dict(zip(table["columns"], r)) for r in table["rows"]]
        assert [(r["src"], r["row_cnt"], r["notnull_cnt"], r["matched_cnt"]) for r in rows] == [
            (PLAN, 180, 180, 180), (FCST, 663, 663, 660), (APPL, 100, 55, 55)]          # 预测表 3 行挂不到机会点；审批表回写的 55 个都能找到
        assert abs(rows[1]["match_rate"] - 0.9955) < 1e-6 and rows[2]["match_rate"] == 1

    def test_rendered_script_is_readonly_and_says_how_to_log(self, script):
        text = oc.render_script_sql(script)
        assert text.startswith("-- 指向检查脚本") and "profile/results/编号.json" in text and "-- [S001] 指向「机会点」" in text
        oc.ensure_readonly(script)                        # 不抛

    def test_statement_ids_are_stable_and_only_grow(self, facts, script):
        """脚本重新生成：SQL 没变的沿用旧编号（旧结果不用重跑），新加的排往后、删掉的不复用。"""
        model = reference_model(facts)
        extra = {"name": "临时对象", "source": CUST, "key": {"column": "cust_id"}, "members": [],
                 "pointers": [{"asset": APPL, "column": "cust_id"}]}
        script2 = oc.build_profile_script(om.build_network({**model, "objects": [extra] + model["objects"]}, facts, None), facts, script)
        by_key = {s["key"]: s["id"] for s in script2["statements"]}
        assert by_key == {"临时对象": "S006", "机会点": "S001", "客户": "S002", "审批单": "S003", "产品": "S004", "客户经理": "S005"}
        script3 = oc.build_profile_script(om.build_network({**model, "objects": [extra] + model["objects"][1:]}, facts, None), facts, script2)
        ids3 = [s["id"] for s in script3["statements"]]
        assert [s["id"] for s in script3["statements"] if s["kind"] == "pointers"] == ["S002", "S003", "S006"]
        assert "S001" not in ids3 and ids3 == sorted(ids3)                           # 机会点删了，它的指向列变成还没归指向的列、另起新编号；S001 不给别的用

    def test_an_object_without_pointers_or_without_a_home_has_no_statement(self, facts):
        model = reference_model(facts)
        script = oc.build_profile_script(om.build_network(model, facts, None), facts, None)
        assert [s["kind"] for s in script["statements"]] == ["pointers"] * 3 + ["weak"] * 2   # 没主表的对象做不了指向检查，两组以上指向的做弱验证
        model2 = {**model, "objects": [{**o, "pointers": []} for o in model["objects"]]}
        assert oc.build_profile_script(om.build_network(model2, facts, None), facts, script)["statements"] == []

    def test_date_placeholders_follow_the_date_flag_and_the_flag_is_remembered(self, facts, script):
        """--date 指定就用它；没指定用各表最新分区。--date 记在脚本里：之后记结果没带 --date 也按同一个日期起草，指纹才对得上。"""
        model = reference_model(facts)
        net = om.build_network(model, facts, None)
        d = oc.build_profile_script(net, facts, None, date="2026-12-18")
        assert d["date"] == "2026-12-18" and "WHERE data_date = '2026-12-18'" in d["statements"][0]["sql"] and d["statements"][0]["where"][INFO] == "WHERE data_date = '2026-12-18'"
        again = oc.build_profile_script(net, facts, d)                        # 记结果时：没带 --date，沿用脚本里记着的日期
        assert again["date"] == "2026-12-18" and [s["fingerprint"] for s in again["statements"]] == [s["fingerprint"] for s in d["statements"]]
        no_date = oc.build_profile_script(net, facts, None)
        assert no_date["date"] == "" and "(SELECT MAX(data_date)" in no_date["statements"][0]["sql"]

    def test_condition_prose_is_stripped_and_types_are_aligned(self, facts):
        """必带条件里夹的说明文字不进 WHERE；两侧类型不同的指向，两侧都转成文本再比（高斯 DWS：CAST(... AS VARCHAR)），并在语句里注明。"""
        model = reference_model(facts)
        f2 = copy.deepcopy(facts)
        info = next(a for a in f2["assets"] if a["name"] == INFO)
        info["must_filters"][0]["condition"] += " -- 按日分区必带"                     # 模型把说明写进了 condition
        info["must_filters"].append({"condition": "del_flag = 'N'（有效记录）", "why": "说明"})
        next(c for c in info["columns"] if c["name"] == "opp_id")["type"] = "NUMBER(20)"      # 机会点主表的键是数值，方案表的 opp_id 是字符
        s = oc.build_profile_script(om.build_network(model, f2, None), f2, None)["statements"][0]
        assert s["where"][INFO] == "WHERE data_date = (SELECT MAX(data_date) FROM dws.dwb_opp_info_d) AND del_flag = 'N'"
        assert "ON TRIM(CAST(t.opp_id AS VARCHAR)) = TRIM(CAST(h.opp_id AS VARCHAR))" in s["sql"]
        assert s["casts"] == [f"{PLAN}.opp_id(str) ↔ {INFO}.opp_id(num)：类型不同，两侧转成文本再比", f"{FCST}.opp_id(str) ↔ {INFO}.opp_id(num)：类型不同，两侧转成文本再比",
                              f"{APPL}.opp_id(str) ↔ {INFO}.opp_id(num)：类型不同，两侧转成文本再比"]
        assert oc._clean_condition("data_date = '<数据日期>' AND del_flag = 'N' AND 状态有效 /* 注释 */") == "data_date = '<数据日期>' AND del_flag = 'N'"

    def test_a_changed_statement_keeps_its_id_but_gets_a_new_fingerprint(self, facts, script):
        """对象里加了一条指向：编号不变，SQL 变了、指纹变——旧结果作废，要重跑这一条。"""
        model = reference_model(facts)
        objs = [{**o, "pointers": o["pointers"] + [{"asset": CUST, "column": "region_id"}]} if o["name"] == "客户" else o for o in model["objects"]]
        script2 = oc.build_profile_script(om.build_network({**model, "objects": objs}, facts, None), facts, script)
        by_key = {s["key"]: s for s in script2["statements"]}
        assert by_key["客户"]["id"] == "S002" and by_key["客户"]["fingerprint"] != script["statements"][1]["fingerprint"]
        assert by_key["机会点"]["fingerprint"] == script["statements"][0]["fingerprint"] and by_key["机会点"]["sql"] == script["statements"][0]["sql"]


class TestLogAndJudge:
    def test_each_pointer_gets_a_row_with_identity_and_the_claims_verdict(self, script):
        ev = oc.judge(_statement_entries(script), script=script)
        rows = {(r["object"], r["asset"], r["column"]): r for r in ev["profile"]["rows"]}
        assert len(rows) == 11 and not ev["errors"] and not ev["stale"]           # 7 条指向检查的行 + 4 行弱验证（两对、每对两行）
        plan, fcst, cust = rows[("机会点", PLAN, "opp_id")], rows[("机会点", FCST, "opp_id")], rows[("客户", INFO, "cust_id")]
        assert plan["identity"] is True and plan["holds"] is True and plan["orphan_cnt"] == 0 and plan["sid"] == "S001" and plan["to"] == "opp_id"
        assert fcst["identity"] is False and fcst["holds"] is False and fcst["orphan_cnt"] == 3   # 默认主张是全部匹配：预测表 3 行没对上
        assert cust["identity"] is True and cust["sid"] == "S002"
        wk = rows[("产品", INFO, "prod_code")]
        assert wk["kind"] == "weak" and wk["partner"] == f"{APPL}.prod_code" and wk["both_cnt"] == 5 and wk["a_in_b_rate"] == 1 and wk["holds"] is True and wk["sid"] == "S004"
        assert [c["kind"] for c in ev["checks"]] == ["指向检查"] * 3 + ["弱验证"] * 2 and [c["holds"] for c in ev["checks"]] == [False, True, True, True, True]
        assert ev["checks"][0]["id"] == "O001" and ev["checks"][0]["sid"] == "S001" and ev["checks"][0]["claim_type"] == "identity"

    def test_a_threshold_claim_logged_with_the_result_wins_and_the_last_log_wins(self, script):
        entries = _statement_entries(script)                                        # 先按默认主张记一遍
        entries += _statement_entries(script, {"机会点": "all(match_rate >= 0.99)"})  # 看了结果：它仍是可用的键，按阈值重记
        ev = oc.judge(entries, script=script)
        fcst = next(r for r in ev["profile"]["rows"] if r["asset"] == FCST and r["object"] == "机会点")
        assert fcst["identity"] is False and fcst["holds"] is True and fcst["claim"] == "all(match_rate >= 0.99)"
        assert [c["holds"] for c in ev["checks"]] == [True, True, True, True, True] and ev["checks"][0]["claim_type"] == "threshold"

    def test_checks_are_numbered_by_content_and_bad_records_are_isolated(self, script):
        good = {"type": "check", "purpose": "p", "check_kind": "基数", "sql": "SELECT 1 AS n", "claim": "n = 1",
                "columns": ["n"], "rows": [[1]], "logged_at": "2026-12-30 00:00:00"}
        entries = _statement_entries(script) + [good, {"type": "check", "purpose": "没结果"}, "不是对象", {"type": "x"}]
        ev = oc.judge(entries, script=script)
        assert [c["id"] for c in ev["checks"]] == ["O001", "O002", "O003", "O004", "O005", "O006", "O007"]
        assert ev["checks"][5]["holds"] is True and ev["checks"][6]["holds"] is None    # 没结果的记成判不了，不拖垮别的
        assert len(ev["errors"]) == 2                                                 # 不是对象 / 认不出类型的记录隔离
        ids = [c["id"] for c in ev["checks"]]
        again = oc.judge(entries + [dict(good, logged_at="2026-12-30 01:00:00")], known=ev["ids"], script=script)
        assert [c["id"] for c in again["checks"]] == ids                                 # 同一笔不管记几次编号不变

    def test_results_of_statements_that_changed_or_vanished_are_not_used(self, script):
        entries = _statement_entries(script)
        changed = {**script, "statements": [{**s, "fingerprint": "deadbeef0000"} if s["id"] == "S002" else s for s in script["statements"]]}
        ev = oc.judge(entries, script=changed)
        assert any("S002" in s and "语句变了" in s for s in ev["stale"]) and {r["sid"] for r in ev["profile"]["rows"]} == {"S001", "S003", "S004", "S005"}
        ev = oc.judge(entries, script={**script, "statements": script["statements"][1:]})
        assert any("S001" in s and "已经没有" in s for s in ev["stale"])

    def test_make_check_requires_purpose_sql_result_and_claim_columns(self):
        with pytest.raises(oc.CheckError):
            oc.make_check("", "SELECT 1", [{"columns": ["n"], "rows": [[1]]}])
        with pytest.raises(oc.CheckError):
            oc.make_check("p", "", [{"columns": ["n"], "rows": [[1]]}])
        with pytest.raises(oc.CheckError):
            oc.make_check("p", "SELECT 1", [])
        with pytest.raises(oc.CheckError):
            oc.make_check("p", "SELECT 1", [{"columns": ["n"], "rows": [[1]]}], claim="nope = 0")

    def test_log_file_roundtrip(self, tmp_path):
        log = tmp_path / "data_log.jsonl"
        assert oc.read_log(log) == []
        assert oc.append_log(log, {"type": "check", "n": 1}) == 1 and oc.append_log(log, {"type": "check", "n": 2}) == 2
        assert oc.read_log(log) == [{"type": "check", "n": 1}, {"type": "check", "n": 2}]
        log.write_text("{not json\n", encoding="utf-8")
        with pytest.raises(oc.CheckError):
            oc.read_log(log)

    def test_evidence_side_car(self, tmp_path):
        ev = {"checks": [], "profile": None, "errors": [], "stale": [], "ids": {"a": "O001"}}
        oc.save_evidence(ev, tmp_path)
        assert oc.load_evidence(tmp_path)["ids"] == {"a": "O001"}
        assert oc.load_evidence(tmp_path / "nope") == {"checks": [], "profile": None, "errors": [], "stale": [], "ids": {}}
        (tmp_path / "data_evidence.json").write_text("[1]", encoding="utf-8")
        assert oc.load_evidence(tmp_path)["checks"] == []


class TestReportAndCited:
    def test_cited_ids_keeps_order_and_dedupes(self):
        assert oc.cited_ids(["O003 成立", "O001", "O003"]) == ["O003", "O001"]
        assert oc.cited_ids("O002") == ["O002"] and oc.cited_ids(None) == []

    def test_report_lists_pointers_checks_mismatches_and_stale_results(self, script):
        entries = _statement_entries(script)
        text = oc.render_verification_report(oc.judge(entries, script=script), "网")
        assert "## 指向检查" in text and "| S001 | 机会点 | DWB_OPP_FCST_M | opp_id → opp_id | 663 | 663 | 113 | 660 | 99.6% | 不成立 |" in text
        assert "## 没全部匹配的指向" in text and "S001 机会点 ← DWB_OPP_FCST_M.opp_id（→ 主表的 opp_id）：不成立，非空 663、找到 660，匹配率 99.6%" in text
        assert "## 弱验证（没有主表的对象：指向两两对照）" in text and "| S004 | 产品 | DWB_OPP_INFO_D.prod_code | DWB_OPP_APPROVAL_D.prod_code | 5 | 5 | 100.0% | 对得上 |" in text
        assert "## 检查记录" in text and "| O001 | 指向检查 |" in text
        stale = oc.judge(entries, script={**script, "statements": script["statements"][1:]})
        assert "## 对不上的结果" in oc.render_verification_report(stale, "网")
