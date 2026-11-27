"""批量分析测试。

验证多规则组批量解析 + 交付件生成 + 分批控制。

运行:
    pytest tests/test_batch.py -v
"""

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANALYZER_REF = PROJECT_ROOT / "dws-pipeline-analyzer" / "references"
FIXTURES = PROJECT_ROOT / "tests" / "fixtures" / "analyzer"
sys.path.insert(0, str(ANALYZER_REF))
sys.path.insert(0, str(FIXTURES))

from _build_xlsx import build_xlsx


def _make_multi_group_xlsx(path, num_groups=3):
    """构造含多个规则组的 Excel。"""
    rules = []
    for g in range(num_groups):
        grp = f"GR{g+1:03d}"
        en = f"DWB_TEST_{g+1}_F"
        rules.append({"rule_code": f"R{g*2+1:04d}", "rule_type": 1, "exec_sequence": 1,
                      "target_schema": "dws", "target_table": f"tmp_{g}", "delete_mode": "1",
                      "query_sql": f"SELECT a.id, a.amount FROM ods.src_{g} a WHERE a.del='N'",
                      "rule_name": "源头", "rule_group_code": grp, "rule_group_en": en})
        rules.append({"rule_code": f"R{g*2+2:04d}", "rule_type": 1, "exec_sequence": 2,
                      "target_schema": "dws", "target_table": f"dwb_test_{g}_f", "delete_mode": "1",
                      "query_sql": f"SELECT t.id, SUM(t.amount) AS total FROM dws.tmp_{g} t GROUP BY t.id",
                      "rule_name": "汇总", "rule_group_code": grp, "rule_group_en": en})
    build_xlsx(str(path), rules=rules)
    return str(path)


@pytest.fixture
def multi_group_xlsx(tmp_path):
    return _make_multi_group_xlsx(tmp_path / "multi.xlsx")


class TestBatchAnalysis:
    """批量分析基本功能。"""

    def test_batch_generates_all_groups(self, multi_group_xlsx, tmp_path):
        """批量生成所有规则组的交付件"""
        from batch import run_batch
        out = str(tmp_path / "output")
        results = run_batch(multi_group_xlsx, out, batch_size=50, no_ai=True)

        assert len(results) == 3, f"应处理 3 个规则组，实际 {len(results)}"
        for r in results:
            assert r.success, f"{r.rule_group_en} 应成功，错误: {r.error}"

    def test_batch_creates_output_dirs(self, multi_group_xlsx, tmp_path):
        """每个规则组应有独立输出目录"""
        from batch import run_batch
        out = str(tmp_path / "output")
        results = run_batch(multi_group_xlsx, out, batch_size=50, no_ai=True)

        for r in results:
            out_path = Path(r.output_dir)
            assert out_path.exists(), f"输出目录应存在: {out_path}"

    def test_batch_dirs_named_per_group_not_global(self, multi_group_xlsx, tmp_path):
        """防回归：不同规则组必须用各自英文名建目录，不能用全局英文名撞名覆盖。

        历史 bug：RawRule 没存每行 rule_group_en，batch 用了 read_excel 返回的
        全局 rule_group_en（取第一个非空），导致所有 code 不同的组撞同一个目录名
        → 全写进同一目录互相覆盖。此用例锁定该回归。
        """
        from batch import run_batch
        out = str(tmp_path / "output")
        results = run_batch(multi_group_xlsx, out, batch_size=50, no_ai=True)

        # 3 个组的 output_dir 必须两两不同（目录名各自独立）
        dirs = {Path(r.output_dir).name for r in results}
        assert len(dirs) == 3, f"3 个组应有 3 个独立目录，实际 {dirs}"
        # 目录名应是各自英文名，且都落在 output 基础目录下
        for r in results:
            name = Path(r.output_dir).name
            assert name == r.rule_group_en, f"目录名 {name} 应等于规则组英文名 {r.rule_group_en}"
            assert str(Path(r.output_dir).parent) == out, f"应在基础目录下: {r.output_dir}"

    def test_batch_generates_deliverables(self, multi_group_xlsx, tmp_path):
        """每个规则组应生成四个交付件"""
        from batch import run_batch
        out = str(tmp_path / "output")
        results = run_batch(multi_group_xlsx, out, batch_size=50, no_ai=True)

        for r in results:
            if not r.success:
                continue
            out_path = Path(r.output_dir)
            assert (out_path / "mapping.xlsx").exists(), f"mapping.xlsx 应存在"
            assert (out_path / "asset_report.html").exists(), f"asset_report.html 应存在"
            assert (out_path / "tech_design.md").exists(), f"tech_design.md 应存在"
            assert (out_path / "knowledge_draft.json").exists(), f"knowledge_draft.json 应存在"

    def test_batch_knowledge_has_data_blocks_and_summary(self, multi_group_xlsx, tmp_path):
        """防回归：批量产出的 knowledge 必须含 data_blocks 和 structured_summary。

        历史 bug：批量 _process_group 与单条 run_analyze 是两套独立写的逻辑，单条
        路径有 Step 5e（build_data_blocks + build_structured_step_summary），批量
        路径漏掉了，导致 asset_report.html 的「数据块」部分空白。此用例锁定：批量
        产出的 knowledge_draft.json 里每个 step 都应有 data_blocks 和
        structured_summary，与单条路径产出一致。
        """
        import json
        from batch import run_batch
        out = str(tmp_path / "output")
        results = run_batch(multi_group_xlsx, out, batch_size=50, no_ai=True)

        for r in results:
            if not r.success:
                continue
            draft_path = Path(r.output_dir) / "knowledge_draft.json"
            knowledge = json.loads(draft_path.read_text(encoding="utf-8"))
            df_steps = knowledge.get("data_flow", {}).get("steps", [])
            assert df_steps, f"{r.rule_group_en}: data_flow.steps 不应为空"
            for ds in df_steps:
                assert "data_blocks" in ds, \
                    f"{r.rule_group_en} step {ds.get('step_id')}: 缺 data_blocks（数据块应生成）"
                assert "structured_summary" in ds, \
                    f"{r.rule_group_en} step {ds.get('step_id')}: 缺 structured_summary"

    def test_batch_knowledge_matches_single_path(self, multi_group_xlsx, tmp_path):
        """防回归：批量路径与单条路径产出 knowledge 结构必须一致。

        终极验证：批量 _process_group 和单条 main 现在共用 analyze_pipeline，所以
        用同一份规则组数据，分别走「直接调 analyze_pipeline」和「批量 run_batch」，
        两者的 knowledge 结构（顶层字段、meta 字段、step 的 data_blocks/
        structured_summary、business_logic.step_descriptions）必须一致。这锁定了
        「单一真相」——以后单条路径任何变更，批量自动同步，不再可能漂移。
        """
        import json
        from analyzer import read_excel, detect_dialect, analyze_pipeline
        from batch import run_batch

        # 1) 单条路径：直接调 analyze_pipeline（取第一个规则组的数据）
        raw = read_excel(multi_group_xlsx)
        all_rules = raw["rules"]
        global_group_en = (raw.get("rule_group_en") or "").strip()
        from batch import _group_rules_by_code
        groups = _group_rules_by_code(all_rules, global_group_en)
        g0 = groups[0]
        sqls = [r.query_sql for r in g0["rules"] if r.query_sql]
        dialect = detect_dialect(sqls)
        single_kj, _ = analyze_pipeline(
            g0["rules"], raw.get("target_fields", {}), raw.get("group_variables", {}),
            dialect, rule_group_code=g0["rule_group_code"],
        )

        # 2) 批量路径
        out = str(tmp_path / "output")
        results = run_batch(multi_group_xlsx, out, batch_size=50, no_ai=True)
        batch_r0 = next(r for r in results if r.rule_group_code == g0["rule_group_code"])
        batch_kj = json.loads(
            (Path(batch_r0.output_dir) / "knowledge_draft.json").read_text(encoding="utf-8"))

        # 3) 结构一致性断言
        # 顶层字段集合一致
        assert set(single_kj.keys()) == set(batch_kj.keys()), \
            f"顶层字段不一致: 单条={set(single_kj.keys())} 批量={set(batch_kj.keys())}"
        # meta 字段集合一致
        assert set(single_kj["meta"].keys()) == set(batch_kj["meta"].keys()), \
            f"meta 字段不一致: 单条={set(single_kj['meta'].keys())} 批量={set(batch_kj['meta'].keys())}"
        # data_flow.steps 每步都含 data_blocks 和 structured_summary（批量也不能漏）
        for ds in batch_kj["data_flow"]["steps"]:
            assert "data_blocks" in ds, "批量 step 缺 data_blocks"
            assert "structured_summary" in ds, "批量 step 缺 structured_summary"
        # business_logic.step_descriptions 非空（批量也要有自动生成的步骤描述）
        assert batch_kj["business_logic"]["step_descriptions"], \
            "批量 business_logic.step_descriptions 不应为空（应与单条一致自动生成）"
        assert len(batch_kj["business_logic"]["step_descriptions"]) == \
               len(single_kj["business_logic"]["step_descriptions"]), \
            "步骤描述数量不一致"

    def test_batch_size_split(self, multi_group_xlsx, tmp_path):
        """分批处理：batch_size=2 时 3 个组应分 2 批"""
        from batch import run_batch
        out = str(tmp_path / "output")
        results = run_batch(multi_group_xlsx, out, batch_size=2, no_ai=True)
        assert len(results) == 3, f"应处理 3 个规则组"

    def test_batch_same_name_different_code_not_overwritten(self, tmp_path):
        """防回归：英文名相同、编码不同的规则组（实时/离线区）不得互相覆盖。

        历史 bug：输出目录名只用 rule_group_en，当两个 code 不同但英文名相同的组
        （典型：实时区 RT + 离线区 OFF，表英文名相同）同时存在时，两者写进同一目录
        互相覆盖（generate_* 均覆盖写），后跑的组把先跑的组完整覆盖，造成该英文名
        下只有一组交付件、另一组丢失。此用例锁定：同名组目录追加 code 去重，
        两组各自独立、交付件都不丢。
        """
        import openpyxl
        # 两组：code 不同（RT001 实时 / OFF001 离线），英文名相同
        rules = [
            {"rule_code": "R1", "rule_type": 1, "exec_sequence": 1,
             "target_schema": "dws", "target_table": "dwb_same_f_rt", "delete_mode": "1",
             "query_sql": "SELECT a.id, 'RT' AS zone FROM ods.src_rt a",
             "rule_name": "实时", "rule_group_code": "RT001", "rule_group_en": "DWB_SAME_F"},
            {"rule_code": "R2", "rule_type": 1, "exec_sequence": 1,
             "target_schema": "dws", "target_table": "dwb_same_f_off", "delete_mode": "1",
             "query_sql": "SELECT b.id, 'OFF' AS zone FROM ods.src_off b",
             "rule_name": "离线", "rule_group_code": "OFF001", "rule_group_en": "DWB_SAME_F"},
        ]
        xlsx = str(tmp_path / "samename.xlsx")
        build_xlsx(xlsx, rules=rules)

        from batch import run_batch
        out = str(tmp_path / "output")
        results = run_batch(xlsx, out, batch_size=50, no_ai=True)

        # 1) 两组都被处理
        assert len(results) == 2, f"应处理 2 个规则组，实际 {len(results)}"
        for r in results:
            assert r.success, f"{r.rule_group_code} 应成功: {r.error}"

        # 2) 两组输出目录必须不同（不互相覆盖）
        dirs = {Path(r.output_dir).name for r in results}
        assert len(dirs) == 2, f"同名不同码组应有 2 个独立目录，实际 {dirs}"
        # 目录名都含 code 后缀（去重生效）
        for r in results:
            d = Path(r.output_dir).name
            assert r.rule_group_code in d, f"目录 {d} 应含 code {r.rule_group_code}"

        # 3) 两组交付件都存在，内容各自独立（核心：不互相覆盖）
        for r in results:
            op = Path(r.output_dir)
            assert (op / "mapping.xlsx").exists(), f"{r.rule_group_code}: mapping.xlsx 丢失"
            assert (op / "asset_report.html").exists(), f"{r.rule_group_code}: asset_report 丢失"
            assert (op / "tech_design.md").exists(), f"{r.rule_group_code}: tech_design 丢失"
            # target_table 不同 → tech_design.md 内容应不同（证明各自独立、非覆盖）
        td_rt = next(Path(r.output_dir) / "tech_design.md" for r in results if r.rule_group_code == "RT001").read_text(encoding="utf-8")
        td_off = next(Path(r.output_dir) / "tech_design.md" for r in results if r.rule_group_code == "OFF001").read_text(encoding="utf-8")
        assert td_rt != td_off, "实时/离线两组 tech_design 内容相同 → 说明被互相覆盖了"

    def test_batch_single_group_crash_does_not_kill_batch(self, tmp_path, monkeypatch):
        """防回归：一批里某组处理崩溃，不得拖垮同批其它组。

        历史 bug：_run_batch_inprocess 用列表推导 [_process_group(g) for g in groups]，
        一旦某组抛出 _process_group 内 try 未覆盖的异常（openpyxl 写 Excel、json
        序列化、OOM 等），整个列表推导中断，该组之后的组都不会被处理 → 表现为
        「一批里有的组正常、有的组直接没有文件夹」。此用例锁定：中间组崩溃时，
        前后组都正常生成交付件，失败组也有 output_dir 可追踪。

        注：主流程走子进程隔离，monkeypatch 不跨进程；这里直接测 _run_batch_inprocess
        （子进程入口 _run_child_batch 与降级路径都调用它），覆盖两条执行路径。
        """
        # 3 个组：A 正常 / B 将被注入崩溃 / C 正常（C 排在 B 之后，验证不被拖垮）
        rules = [
            {"rule_code": "R1", "rule_type": 1, "exec_sequence": 1,
             "target_schema": "dws", "target_table": "f_a", "delete_mode": "1",
             "query_sql": "SELECT a.id FROM ods.src_a a",
             "rule_name": "A", "rule_group_code": "GRP_A", "rule_group_en": "DWB_A_F"},
            {"rule_code": "R2", "rule_type": 1, "exec_sequence": 1,
             "target_schema": "dws", "target_table": "f_b", "delete_mode": "1",
             "query_sql": "SELECT b.id FROM ods.src_b b",
             "rule_name": "B", "rule_group_code": "GRP_B", "rule_group_en": "DWB_B_F"},
            {"rule_code": "R3", "rule_type": 1, "exec_sequence": 1,
             "target_schema": "dws", "target_table": "f_c", "delete_mode": "1",
             "query_sql": "SELECT c.id FROM ods.src_c c",
             "rule_name": "C", "rule_group_code": "GRP_C", "rule_group_en": "DWB_C_F"},
        ]
        xlsx = str(tmp_path / "crash.xlsx")
        build_xlsx(xlsx, rules=rules)

        # 注入：处理 GRP_B 时抛异常（模拟 _process_group 内 try 穿透的极端异常，
        # 如 openpyxl IllegalCharacterError、OOM 被杀等）
        import batch as batch_mod
        real_process = batch_mod._process_group

        def crashing_process(group, *args, **kwargs):
            if group["rule_group_code"] == "GRP_B":
                raise RuntimeError("模拟崩溃：openpyxl 写 Excel 失败")
            return real_process(group, *args, **kwargs)

        monkeypatch.setattr(batch_mod, "_process_group", crashing_process)

        out = str(tmp_path / "output")
        # 直接调 _run_batch_inprocess（子进程与降级路径共用），不经过子进程封装
        results = batch_mod._run_batch_inprocess(xlsx, out, no_ai=True, ddl_dir="",
                                                  batch_start=0, batch_end=3)

        # 3 组都被处理（崩溃组也返回了失败结果，没让批处理中断）
        assert len(results) == 3, f"应处理 3 组，实际 {len(results)}"
        by_code = {r.rule_group_code: r for r in results}
        # A、C 正常（C 在崩溃组之后，验证不被拖垮）
        assert by_code["GRP_A"].success, f"GRP_A 应成功: {by_code['GRP_A'].error}"
        assert by_code["GRP_C"].success, f"GRP_C 应成功（崩溃组之后的组不得被拖垮）: {by_code['GRP_C'].error}"
        # B 失败但可追踪
        assert not by_code["GRP_B"].success, "GRP_B 应标记失败"
        assert by_code["GRP_B"].error, "失败组应有错误信息"
        assert by_code["GRP_B"].output_dir, "失败组应有 output_dir 可追踪定位"
        # A、C 交付件确实生成了
        for code in ("GRP_A", "GRP_C"):
            op = Path(by_code[code].output_dir)
            assert (op / "mapping.xlsx").exists(), f"{code}: mapping.xlsx 应存在"

    def test_batch_stdout_never_has_per_group_detail(self, multi_group_xlsx, tmp_path, capsys):
        """防回归：逐组详细内容绝不能进 stdout。

        铁律：stdout 只允许出现与规则组数无关的常数级简要信息（批次进度、失败计数）。
        逐组 [OK]/组名等内容与规则组数成正比，大批量时累积超出上游捕获管道上限
        （如 AI 工具捕获 stdout），整个进程树会被 SIGKILL——典型表现为「前两批正常、
        第三批起步即被杀」。早期曾用 --verbose 开关把逐组内容打到 stdout，正是这起
        故障的根因（已移除该参数）。
        """
        from batch import run_batch
        out = str(tmp_path / "output")
        run_batch(multi_group_xlsx, out, batch_size=50, no_ai=True)
        captured = capsys.readouterr()

        # 核心铁律：逐组详细绝不进 stdout
        assert "[OK]" not in captured.out, "逐组 [OK] 不应进 stdout（应去日志）"
        assert "DWB_TEST_" not in captured.out, "逐组规则组名不应进 stdout（应去日志）"

        # 日志始终落盘
        log_dir = Path(out) / "batch_logs"
        assert log_dir.exists(), "应生成日志目录"
        logs = list(log_dir.glob("batch_*.log"))
        assert logs, "应生成批次日志文件"
        log_text = "\n".join(lf.read_text(encoding="utf-8") for lf in logs)
        assert "[OK]" in log_text, "逐组 [OK] 应写入日志文件"

    def test_batch_no_ai_skips_summary(self, multi_group_xlsx, tmp_path):
        """--no-ai 时不生成 knowledge_summary.md"""
        from batch import run_batch
        out = str(tmp_path / "output")
        results = run_batch(multi_group_xlsx, out, batch_size=50, no_ai=True)
        for r in results:
            if r.success:
                assert not r.has_ai, "no_ai 时不应标记 has_ai"

    def test_batch_with_ai_generates_summary(self, multi_group_xlsx, tmp_path):
        """启用 AI 时生成 knowledge_summary.md"""
        from batch import run_batch
        out = str(tmp_path / "output")
        results = run_batch(multi_group_xlsx, out, batch_size=50, no_ai=False)
        for r in results:
            if r.success:
                assert r.has_ai, "启用 AI 时应标记 has_ai"
                assert (Path(r.output_dir) / "knowledge_summary.md").exists(), \
                    "knowledge_summary.md 应存在"

    def test_batch_error_handling(self, tmp_path):
        """有错误规则组时，其他组应正常处理"""
        import openpyxl
        # 构造一个有问题的 Excel（空 SQL）
        rules = [
            {"rule_code": "R1", "rule_type": 1, "exec_sequence": 1,
             "target_schema": "dws", "target_table": "f1", "delete_mode": "1",
             "query_sql": "SELECT a.id FROM ods.t a", "rule_name": "正常",
             "rule_group_code": "GR001", "rule_group_en": "OK_F"},
            {"rule_code": "R2", "rule_type": 1, "exec_sequence": 1,
             "target_schema": "dws", "target_table": "f2", "delete_mode": "1",
             "query_sql": "", "rule_name": "空SQL",
             "rule_group_code": "GR002", "rule_group_en": "EMPTY_F"},
        ]
        xlsx = str(tmp_path / "mixed.xlsx")
        build_xlsx(xlsx, rules=rules)

        from batch import run_batch
        out = str(tmp_path / "output")
        results = run_batch(xlsx, out, batch_size=50, no_ai=True)
        # 至少一个应成功
        success = [r for r in results if r.success]
        assert len(success) >= 1, f"至少一个应成功，实际 {results}"


# ═══════════════════════════════════════════════════════════════
# 多文件目录形态（v1.31）：--input 目录 → 逐 xlsx 批量，跨文件重复组跳过
# ═══════════════════════════════════════════════════════════════

def _make_grouped_xlsx(path, groups):
    """按 (code, en) 清单构造多规则组 Excel（每组 1 条规则）。"""
    rules = []
    for i, (code, en) in enumerate(groups):
        rules.append({"rule_code": f"R{i+1:04d}", "rule_type": 1, "exec_sequence": 1,
                      "target_schema": "dws", "target_table": f"tbl_{code.lower()}",
                      "delete_mode": "1",
                      "query_sql": f"SELECT a.id FROM ods.src_{i} a WHERE a.del='N'",
                      "rule_name": "源头", "rule_group_code": code, "rule_group_en": en})
    build_xlsx(str(path), rules=rules)
    return path


class TestMultiFileDir:
    """目录输入：多个 xlsx（每个含多个规则组）→ 多资产输出。"""

    def _make_dir(self, tmp_path):
        d = tmp_path / "batch_input"
        d.mkdir()
        _make_grouped_xlsx(d / "f1.xlsx", [("GR001", "DWB_A_F"), ("GR002", "DWB_B_F")])
        # GR002 与 f1 完全同身份（同码同名）= 重复导出；GR003 是新资产
        _make_grouped_xlsx(d / "f2.xlsx", [("GR002", "DWB_B_F"), ("GR003", "DWB_C_F")])
        (d / "readme.txt").write_text("非 xlsx 应被忽略", encoding="utf-8")
        return d

    def test_multi_file_all_assets_output(self, tmp_path):
        """2 文件 4 组（1 组重复）→ 3 个资产目录，重复组只跑一次。"""
        from batch import _run_batch_multi_file
        out = str(tmp_path / "output")
        results = _run_batch_multi_file(self._make_dir(tmp_path), out,
                                        batch_size=50, no_ai=True, ddl_dir="")
        codes = sorted(r.rule_group_code for r in results)
        assert codes == ["GR001", "GR002", "GR003"], f"重复组 GR002 应只跑一次: {codes}"
        for r in results:
            assert r.success, f"{r.rule_group_en} 应成功: {r.error}"
        produced_dirs = {p.name for p in Path(out).iterdir() if p.is_dir() and p.name != "batch_logs"}
        assert produced_dirs == {"DWB_A_F", "DWB_B_F", "DWB_C_F"}, produced_dirs

    def test_multi_file_subprocess_slicing_aligned_with_skip(self, tmp_path):
        """batch_size=1 强制子进程分批：跳过过滤后父子两侧组序列对齐（切片不错位）。"""
        from batch import _run_batch_multi_file
        out = str(tmp_path / "output")
        results = _run_batch_multi_file(self._make_dir(tmp_path), out,
                                        batch_size=1, no_ai=True, ddl_dir="")
        codes = sorted(r.rule_group_code for r in results)
        assert codes == ["GR001", "GR002", "GR003"], codes
        assert all(r.success for r in results)

    def test_same_code_different_en_both_processed(self, tmp_path):
        """同码不同名（跨文件）≠ 重复资产：两组都产出（目录名不同不互覆盖）。"""
        from batch import _run_batch_multi_file
        d = tmp_path / "batch_input"
        d.mkdir()
        _make_grouped_xlsx(d / "f1.xlsx", [("GR001", "DWB_A_F")])
        _make_grouped_xlsx(d / "f2.xlsx", [("GR001", "DWB_A_L")])
        out = str(tmp_path / "output")
        results = _run_batch_multi_file(d, out, batch_size=50, no_ai=True, ddl_dir="")
        assert sorted(r.rule_group_code for r in results) == ["GR001", "GR001"]
        produced_dirs = {p.name for p in Path(out).iterdir() if p.is_dir() and p.name != "batch_logs"}
        assert produced_dirs == {"DWB_A_F", "DWB_A_L"}, produced_dirs

    def test_empty_dir_exits(self, tmp_path):
        """无 xlsx 的目录 → 报错退出（exit 1）。"""
        from batch import _run_batch_multi_file
        d = tmp_path / "empty"
        d.mkdir()
        with pytest.raises(SystemExit) as ei:
            _run_batch_multi_file(d, str(tmp_path / "out"), 20, True, "")
        assert ei.value.code == 1
