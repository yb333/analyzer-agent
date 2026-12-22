"""资产说明书（语义视角）端到端：走两个技能的生产入口，跨真实边界跑全流程。

    逆向技能  dws-pipeline-analyzer/run.py analyze --input … --output …
                                        → {输出目录}/{资产}/_internal/knowledge_draft.json（引擎，单一真相）
    本体技能  dws-asset-ontology/run.py --asset-dir {资产目录} --stage …
                                        → {资产目录}/asset_manual.md（与 asset_report.html 同级）

验证：逆向入口不再有 evidence / semantic；本体技能没有草稿时 exit 2 并给出 analyze 的命令；
产物落位（说明书在根，过程件在 _internal/ontology/）；只读契约（知识草稿一个字节不变）；
CLI 实际产出的概要 / 画像脚本 / 检查报告 / 说明书与 expected/ 黄金逐行一致。
数据环节模拟模型的做法：在 sqlite 假库上执行 SQL，把结果文本记成一笔笔检查（--stage log）。

逆向技能的子进程慢（要导 sqlglot），只读类用例共享一次 analyze；端到端类用例各自现跑。

运行:
    pytest tests/test_ontology_cli.py -v
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANALYZER_REF = PROJECT_ROOT / "dws-pipeline-analyzer" / "references"
ONTOLOGY_REF = PROJECT_ROOT / "dws-asset-ontology" / "references"
ONT_FIX = PROJECT_ROOT / "tests" / "fixtures" / "ontology"
ANALYZER_RUN = PROJECT_ROOT / "dws-pipeline-analyzer" / "run.py"
ONTOLOGY_RUN = PROJECT_ROOT / "dws-asset-ontology" / "run.py"
FIX = ONT_FIX / "dwb_cust_asset_d"
EXPECTED = ONT_FIX / "expected"
sys.path.insert(0, str(ANALYZER_REF))
sys.path.insert(0, str(ONTOLOGY_REF))
sys.path.insert(0, str(ONT_FIX))

import ontology_checks as ovc  # noqa: E402
import ontology_view as ov  # noqa: E402
from _reference_manual import reference_manual  # noqa: E402
from _sqlite_sim import MODEL_CHECKS, make_db, run_sql, run_sql_text, to_csv  # noqa: E402

T = "dws.dwb_cust_asset_d"

# 埋点地址指到本机一个没人监听的端口：连接立刻被拒，逆向技能的子进程不必等上报超时，也不污染真实统计
ENV = {**os.environ, "ANALYZER_TELEMETRY_ENDPOINT": "http://127.0.0.1:9/usage"}


def _norm_sql(text: str) -> str:
    return re.sub(r"生成时间：[\d-]+ [\d:]+", "生成时间：<T>", text)


def _norm_md(text: str) -> str:
    text = re.sub(r"生成时间 \d{4}-\d\d-\d\d \d\d:\d\d", "生成时间 <T>", text)
    return re.sub(r"分析时间 [^）]+", "分析时间 2026-01-01 00:00:00", text)    # 黄金里草稿的分析时间是定值


def _asset_dir(out) -> Path:
    return Path(out) / "DWB_CUST_ASSET_D"


def _work(out) -> Path:
    return _asset_dir(out) / "_internal" / "ontology"


def _manual(out) -> Path:
    return _asset_dir(out) / "asset_manual.md"


def _analyze(out, fixture=FIX) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(ANALYZER_RUN), "analyze", "--input", str(fixture), "--output", str(out)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180, env=ENV)


def _ont(asset_dir, *args) -> subprocess.CompletedProcess:
    """像模型一样调用本体技能：拿 /analyze 打印的「输出目录」当 --asset-dir。"""
    return subprocess.run(
        [sys.executable, str(ONTOLOGY_RUN), "--asset-dir", str(asset_dir), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=ENV)


def _read(p: Path) -> str:
    return Path(p).read_text(encoding="utf-8")


def _write_manual(out, manual: dict, name: str = "manual.json") -> Path:
    p = _work(out) / name
    p.write_text(json.dumps(manual, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


@pytest.fixture
def out(tmp_path):
    return tmp_path / "output"


@pytest.fixture(scope="module")
def analyzed(tmp_path_factory):
    """模块内共享的一次 analyze：(输出目录, CompletedProcess)。只读类用例都用它。"""
    base = tmp_path_factory.mktemp("analyzed")
    r = _analyze(base)
    assert r.returncode == 0, r.stderr + r.stdout
    return base, r


@pytest.fixture
def con():
    return make_db()


@pytest.fixture
def fresh(out):
    """端到端用例各自现跑一次 analyze，返回 (输出目录, 资产目录)。"""
    assert _analyze(out).returncode == 0
    return out, _asset_dir(out)


def _log(asset_dir, con, check, fields, purpose, sql, workdir, table=None):
    """像模型一样记一笔检查：SQL 在假库上执行，结果写成文本文件，走 --stage log。"""
    table = table if table is not None else run_sql(con, sql)
    res = workdir / f"result_{abs(hash(sql)) % 100000}.txt"
    res.write_text(to_csv(table), encoding="utf-8")
    return _ont(asset_dir, "--stage", "log", "--check", check, "--fields", ",".join(fields),
                "--purpose", purpose, "--sql", sql, "--result-file", str(res))


def _run_investigation(out, con, tmp):
    """模型的调查：先跑可选的基础画像并记账，再按自己的疑问逐条检查并记账。"""
    asset_dir, work = _asset_dir(out), _work(out)
    tables = run_sql_text(con, _read(work / "profile.sql"))
    script = ovc.build_profile_script(ov.load_dossier(asset_dir, with_data=False))
    r = _log(asset_dir, con, "row_count", [], "范围内的总行数（基础画像脚本 S001）",
             script["statements"][0]["sql"], tmp, tables["S001"])
    assert r.returncode == 0, r.stderr + r.stdout
    blocks = "\n".join(to_csv(tables[k]) + "\n" for k in sorted(tables) if k != "S001")
    res = tmp / "profile_blocks.txt"
    res.write_text(blocks, encoding="utf-8")
    r = _ont(asset_dir, "--stage", "log", "--check", "profile",
             "--purpose", "全列基础画像（基础画像脚本 S002 起，共 7 条）",
             "--sql", "（见 profile.sql）", "--result-file", str(res))
    assert r.returncode == 0, r.stderr + r.stdout
    for c in MODEL_CHECKS:
        r = _log(asset_dir, con, c["check"], c["fields"], c["purpose"], c["sql"], tmp)
        assert r.returncode == 0, r.stderr + r.stdout


class TestAnalyzerSide:
    """逆向技能这一侧：只负责 analyze，把资产目录打出来。"""

    def test_analyze_prints_the_asset_dir(self, analyzed):
        out, r = analyzed
        assert any(ln.startswith(f"输出目录: {_asset_dir(out).resolve()}") for ln in r.stdout.splitlines())
        assert (_asset_dir(out) / "_internal" / "knowledge_draft.json").exists()
        assert (_asset_dir(out) / "asset_report.html").exists()
        assert sorted(p.name for p in (_asset_dir(out) / "_internal").iterdir()) == [
            "knowledge_draft.json", "knowledge_summary.md"]           # 不再有证据包目录

    @pytest.mark.parametrize("entry", ["evidence", "semantic"])
    def test_old_export_entries_are_gone(self, entry):
        """原 `run.py evidence` / `run.py semantic` 都删了，不留别名：本体技能直接读知识草稿。"""
        r = subprocess.run([sys.executable, str(ANALYZER_RUN), entry, "--dir", str(FIX)],
                           capture_output=True, text=True, encoding="utf-8", timeout=60, env=ENV)
        assert r.returncode != 0 and ("Script not found" in r.stderr or "invalid choice" in r.stderr)

    def test_bad_artifact_dir_exit_nonzero(self, out, tmp_path):
        empty = tmp_path / "empty"
        empty.mkdir()
        r = _analyze(out, fixture=empty)
        assert r.returncode != 0 and "装配失败" in r.stderr
        assert not _asset_dir(out).exists()


class TestOntologyStages:
    def test_prepare_writes_summary_skeleton_profile(self, analyzed):
        out, _ = analyzed
        asset_dir, work = _asset_dir(out), _work(out)
        r = _ont(asset_dir)
        assert r.returncode == 0, r.stderr
        for label in ("summary:", "manual_skeleton:", "profile（可选的基础画像，纯统计）:"):
            assert label in r.stdout, label
        assert _read(work / "summary.md") == _read(EXPECTED / "summary.md")
        assert _norm_sql(_read(work / "profile.sql")) == _norm_sql(_read(EXPECTED / "profile.sql"))
        assert "# 语义证据概要：DWB_CUST_ASSET_D" in r.stdout              # 概要同时打到 stdout，一次调用够开工
        sk = json.loads(_read(work / "manual_skeleton.json"))
        assert sk["asset"] == "DWB_CUST_ASSET_D" and sk["catalog"]["groups"] == [] and sk["row"]["grain_fields"] == []
        assert "GROUP BY" not in _read(work / "profile.sql")
        assert sorted(p.name for p in work.iterdir()) == ["manual_skeleton.json", "profile.sql", "summary.md"]

    def test_schema_and_checks_need_no_asset(self):
        for stage, marker in (("checks", "# 数据检查的记录约定"), ("schema", "# 资产说明书结构（schema_version 1.0）")):
            r = subprocess.run([sys.executable, str(ONTOLOGY_RUN), "--stage", stage],
                               capture_output=True, text=True, encoding="utf-8", timeout=60, env=ENV)
            assert r.returncode == 0 and marker in r.stdout
        schema = subprocess.run([sys.executable, str(ONTOLOGY_RUN), "--stage", "schema"],
                                capture_output=True, text=True, encoding="utf-8", timeout=60, env=ENV).stdout
        assert "manual_skeleton.json" in schema and "每一列恰好属于一个族" in schema
        checks = subprocess.run([sys.executable, str(ONTOLOGY_RUN), "--stage", "checks"],
                                capture_output=True, text=True, encoding="utf-8", timeout=60, env=ENV).stdout
        assert "key_cnt" in checks and "--asset-dir" in checks

    def test_asset_dir_is_required_and_must_have_the_draft(self, out, tmp_path):
        r = subprocess.run([sys.executable, str(ONTOLOGY_RUN), "--stage", "fields"],
                           capture_output=True, text=True, encoding="utf-8", timeout=60, env=ENV)
        assert r.returncode == 2 and "--asset-dir 必填" in r.stderr
        r = _ont(out / "nope", "--stage", "summary")
        assert r.returncode == 2 and "资产目录不存在" in r.stderr
        empty = tmp_path / "DWB_EMPTY"
        empty.mkdir()
        r = _ont(empty, "--stage", "summary")
        assert r.returncode == 2 and "没有知识草稿" in r.stderr and "run.py analyze" in r.stderr
        assert list(empty.iterdir()) == []                              # 不合格就不留任何东西
        (empty / "_internal").mkdir()
        (empty / "_internal" / "knowledge_draft.json").write_text("[]", encoding="utf-8")
        r = _ont(empty)
        assert r.returncode == 2 and "不像知识草稿" in r.stderr and not (empty / "_internal" / "ontology").exists()

    def test_fields_stage(self, analyzed):
        asset_dir = _asset_dir(analyzed[0])
        r = _ont(asset_dir, "--stage", "fields", "--from", "ods_cust_info_di", "--expressions")
        assert r.returncode == 0 and "# 字段清单（筛出 8 列，共 132 列）" in r.stdout
        assert "MAX(t.cust_name)" in r.stdout
        r = _ont(asset_dir, "--stage", "fields", "--usage", "join", "--json")
        rows = json.loads(r.stdout)
        assert [x["name"] for x in rows] == ["cust_id", "region_id"]
        assert {"lineage_kind", "defined_at", "expressions_by_step", "physical_sources", "usage", "is_pk"} <= set(rows[0])
        r = _ont(asset_dir, "--stage", "fields", "--lineage", "pass_through")
        assert "# 字段清单（筛出 4 列，共 132 列）" in r.stdout and "region_lvl" in r.stdout
        assert _ont(asset_dir, "--stage", "fields", "--from", "no_such_table").stdout.count("筛出 0 列")

    def test_inspect(self, analyzed):
        asset_dir = _asset_dir(analyzed[0])
        r = _ont(asset_dir, "--stage", "inspect", "--family", "G02")
        assert r.returncode == 0 and "# 族候选 G02（24 列）——仅供参考" in r.stdout
        r = _ont(asset_dir, "--stage", "inspect", "--field", "cust_lvl")
        assert r.returncode == 0 and "# 字段 F119：cust_lvl" in r.stdout and "- 表达式（step_2）：`CASE WHEN SUM(" in r.stdout
        assert _ont(asset_dir, "--stage", "inspect", "--search", "hold").stdout.count("is_hold_dep")
        r = _ont(asset_dir, "--stage", "inspect", "--family", "G99")
        assert r.returncode == 1 and "未找到" in r.stdout

    def test_bad_stage_is_arg_error(self, out):
        r = subprocess.run([sys.executable, str(ONTOLOGY_RUN), "--asset-dir", str(out), "--stage", "nope"],
                           capture_output=True, text=True, encoding="utf-8", timeout=60, env=ENV)
        assert r.returncode == 2


class TestFullFlow:
    def test_static_manual_validates_and_renders_draft(self, fresh):
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        _write_manual(out, reference_manual(ov.load_dossier(asset_dir, with_data=False)))
        r = _ont(asset_dir, "--stage", "validate")
        assert r.returncode == 0, r.stderr + r.stdout
        assert "形式校验通过" in r.stdout and "状态: draft" in r.stdout and "未做唯一性检查" in r.stdout
        r = _ont(asset_dir, "--stage", "render")
        assert r.returncode == 0 and "状态 draft" in r.stdout, r.stderr
        # 说明书落在资产目录根，与过程视角的 asset_report.html 同级
        assert sorted(p.name for p in asset_dir.iterdir()) == [
            "_internal", "asset_manual.json", "asset_manual.md", "asset_report.html", "mapping.xlsx", "tech_design.md"]
        assert _norm_md(_read(_manual(out))) == _norm_md(_read(EXPECTED / "asset_manual.static.md"))
        full = json.loads(_read(_manual(out).with_suffix(".json")))
        assert full["status"] == "draft" and len(full["catalog"]["columns"]) == 132 and full["data_checks"] == []

    def test_investigation_to_verified_manual_without_touching_the_draft(self, fresh, con, tmp_path):
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        _write_manual(out, reference_manual(ov.load_dossier(asset_dir, with_data=False)))   # 先声明粒度键
        draft = asset_dir / "_internal" / "knowledge_draft.json"
        before = draft.read_bytes()
        _run_investigation(out, con, tmp_path)
        # 只读契约：记了 12 笔检查，知识草稿一个字节没变；可变状态在 _internal/ontology/ 的 side-car
        assert draft.read_bytes() == before
        de = json.loads(_read(_work(out) / "data_evidence.json"))
        assert [c["check"] for c in de["checks"]] == ["row_count", "profile"] + [c["check"] for c in MODEL_CHECKS]
        assert de["rows"] == 400
        assert len([x for x in _read(_work(out) / "data_log.jsonl").splitlines() if x.strip()]) == 12
        assert _read(_work(out) / "verification_report.md") == _read(EXPECTED / "verification_report.md")
        assert _ont(asset_dir, "--stage", "summary").stdout.count("已记录 12 笔检查") == 1

        _write_manual(out, reference_manual(ov.load_dossier(asset_dir), with_data=True))
        r = _ont(asset_dir, "--stage", "validate")
        assert r.returncode == 0 and "状态: verified" in r.stdout, r.stdout
        r = _ont(asset_dir, "--stage", "render", "--round", "2")
        assert r.returncode == 0 and "状态 verified" in r.stdout, r.stderr
        expected = _read(EXPECTED / "asset_manual.verified.md").replace("第 1 轮", "第 2 轮")
        assert _norm_md(_read(_manual(out))) == _norm_md(expected)
        full = json.loads(_read(_manual(out).with_suffix(".json")))
        assert full["status"] == "verified" and len(full["data_checks"]) == 12 and full["rows"] == 400

    def test_log_prints_verdict_and_gate(self, fresh, con, tmp_path):
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        r = _log(asset_dir, con, "unique", ["cust_id", "data_date"], "每个客户每个日期一行吗（粒度）",
                 "SELECT COUNT(*) AS key_cnt FROM (SELECT DISTINCT cust_id, data_date FROM "
                 "dws.dwb_cust_asset_d) t", tmp_path)
        assert r.returncode == 0, r.stderr
        assert "已记录 C001 唯一性（cust_id、data_date）" in r.stdout and '"unique": null' in r.stdout
        assert "行数 缺" in r.stdout and "说明书里还没声明粒度键" in r.stdout
        r = _log(asset_dir, con, "row_count", [], "行数", f"SELECT COUNT(*) AS row_cnt FROM {T}", tmp_path)
        assert '"row_cnt": 400.0' in r.stdout and "说明书里还没声明粒度键" in r.stdout
        _write_manual(out, reference_manual(ov.load_dossier(asset_dir, with_data=False)))
        r = _ont(asset_dir, "--stage", "report")
        assert r.returncode == 0 and "所声明粒度键的唯一性 成立" in _read(_work(out) / "verification_report.md")
        checks = json.loads(_read(_work(out) / "data_evidence.json"))["checks"]
        assert checks[0]["verdict"]["unique"] is True                  # 有了行数，回头判成立

    def test_log_contract_errors_exit_2(self, fresh, con, tmp_path):
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        good = f"SELECT COUNT(*) AS row_cnt FROM {T}"
        r = _log(asset_dir, con, "grain", [], "类型不认识", good, tmp_path)
        assert r.returncode == 2 and "不认识" in r.stderr
        r = _log(asset_dir, con, "unique", ["F999"], "字段不存在", good, tmp_path)
        assert r.returncode == 2 and "不存在" in r.stderr
        r = _log(asset_dir, con, "unique", ["cust_id"], "缺别名", good, tmp_path)
        assert r.returncode == 2 and "缺列 ['key_cnt']" in r.stderr
        r = _ont(asset_dir, "--stage", "log", "--check", "row_count", "--sql", good)
        assert r.returncode == 2 and "缺结果" in r.stderr
        assert not (_work(out) / "data_log.jsonl").exists()           # 不合约的记录不落盘

    def test_inline_result_and_scope(self, fresh):
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        r = _ont(asset_dir, "--stage", "log", "--check", "row_count", "--purpose", "内联结果",
                 "--scope", "data_date = '2026-12-18'", "--sql",
                 f"SELECT COUNT(*) AS row_cnt FROM {T} WHERE data_date = '2026-12-18'",
                 "--result", "row_cnt\n100")
        assert r.returncode == 0 and '"row_cnt": 100.0' in r.stdout, r.stdout + r.stderr
        entry = json.loads(_read(_work(out) / "data_log.jsonl").splitlines()[0])
        assert entry["scope"] == "data_date = '2026-12-18'" and entry["rows"] == [["100"]]

    def test_report_stage_without_log(self, fresh):
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        r = _ont(asset_dir, "--stage", "report")
        assert r.returncode == 0 and "已重判 0 笔检查记录" in r.stdout
        assert "还没有记录任何数据检查" in _read(_work(out) / "verification_report.md")


class TestGates:
    def test_manual_with_error_fails_validate_and_render(self, fresh):
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        manual = reference_manual(ov.load_dossier(asset_dir, with_data=False))
        manual["catalog"]["groups"] = manual["catalog"]["groups"][1:]            # 漏掉一个族 → 守恒
        _write_manual(out, manual)
        r = _ont(asset_dir, "--stage", "validate")
        assert r.returncode == 1 and "[守恒]" in r.stdout and "没有归进任何族" in r.stdout
        r = _ont(asset_dir, "--stage", "render")
        assert r.returncode == 1 and "不出说明书" in r.stderr and not _manual(out).exists()

    def test_manual_claiming_data_without_checks_is_rejected(self, fresh):
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        manual = reference_manual(ov.load_dossier(asset_dir, with_data=False))
        manual["row"]["confirmation"] = "data"                      # 没查过数据就说数据坐实
        _write_manual(out, manual)
        r = _ont(asset_dir, "--stage", "validate")
        assert r.returncode == 1 and "[等级不可升] row" in r.stdout

    def test_stays_draft_when_grain_refuted(self, fresh, tmp_path):
        """查了、但数据说粒度键不唯一：写了 data 会被退回，状态也只能是草稿。"""
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        con = make_db(dup=True)
        _write_manual(out, reference_manual(ov.load_dossier(asset_dir, with_data=False)))
        _log(asset_dir, con, "row_count", [], "行数", f"SELECT COUNT(*) AS row_cnt FROM {T}", tmp_path)
        _log(asset_dir, con, "unique", ["cust_id", "data_date"], "粒度",
             "SELECT COUNT(*) AS key_cnt FROM (SELECT DISTINCT cust_id, data_date FROM "
             "dws.dwb_cust_asset_d) t", tmp_path)
        de = json.loads(_read(_work(out) / "data_evidence.json"))
        assert de["checks"][1]["verdict"]["unique"] is False
        r = _ont(asset_dir, "--stage", "validate")
        assert r.returncode == 0 and "被数据否证" in r.stdout and "状态: draft" in r.stdout, r.stdout
        manual = reference_manual(ov.load_dossier(asset_dir), with_data=True)
        _write_manual(out, manual)
        r = _ont(asset_dir, "--stage", "validate")
        assert r.returncode == 1 and "[等级不可升] row：写了数据坐实，但唯一性检查的结论是「不唯一」" in r.stdout
        r = _ont(asset_dir, "--stage", "render", "--manual", str(_work(out) / "manual_skeleton.json"))
        assert r.returncode == 1 and "不出说明书" in r.stderr                     # 空骨架过不了守恒

    def test_custom_manual_path_and_missing_manual(self, fresh, tmp_path):
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        manual_path = tmp_path / "my_manual.json"
        manual_path.write_text(json.dumps(reference_manual(ov.load_dossier(asset_dir, with_data=False)),
                                          ensure_ascii=False), encoding="utf-8")
        r = _ont(asset_dir, "--stage", "validate", "--manual", str(manual_path))
        assert r.returncode == 0 and "形式校验通过" in r.stdout
        r = _ont(asset_dir, "--stage", "render")
        assert r.returncode == 2 and "找不到说明书" in r.stderr and "manual_skeleton.json" in r.stderr
