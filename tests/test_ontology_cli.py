"""资产说明书端到端：走两个技能的生产入口，跨真实边界跑全流程。

    逆向技能  dws-pipeline-analyzer/run.py analyze --input … --output …
                                        → {输出目录}/{资产}/_internal/knowledge_draft.json（引擎，单一真相）
    本体技能  dws-asset-ontology/run.py --asset-dir {资产目录} --stage …
                                        → {资产目录}/asset_manual.md（与 asset_report.html 同级）

验证：逆向入口不再有 evidence / semantic；本体技能没有草稿时 exit 2 并给出 analyze 的命令；
每个阶段做完都打印下一步；产物落位（说明书在根，过程件在 _internal/ontology/）；
只读契约（知识草稿一个字节不变）；说明书永远能出，缺口与提醒写在抬头（不拦）；
CLI 实际产出的概要 / 画像脚本 / 结构文档 / 检查报告 / 说明书与 expected/ 黄金逐行一致。
数据环节模拟模型的做法：在 sqlite 假库上执行 SQL，把结果文本记成一笔笔记录（主张由模型写）。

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
from _sqlite_sim import MODEL_CHECKS, make_db, run_sql, run_sql_text, to_json  # noqa: E402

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
    return _asset_dir(out) / "asset_manual.json"          # 说明书只有 JSON（HTML 同名、从它渲染），不出 Markdown


def _analyze(out, fixture=FIX) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(ANALYZER_RUN), "analyze", "--input", str(fixture), "--output", str(out)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180, env=ENV)


def _ont(asset_dir, *args) -> subprocess.CompletedProcess:
    """像模型一样调用本体技能：拿 /analyze 打印的「输出目录」当 --asset-dir。"""
    return subprocess.run(
        [sys.executable, str(ONTOLOGY_RUN), "--asset-dir", str(asset_dir), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=ENV)


def _ont_no_asset(*args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(ONTOLOGY_RUN), *args],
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


def _log(asset_dir, con, check, tmp, claim=None, fields=None, kind=None, purpose=None, sql=None, table=None):
    """像模型一样记一笔检查：SQL 在假库上执行，结果写成文本文件，走 --stage log。"""
    sql = sql or check["sql"]
    table = table if table is not None else run_sql(con, sql)
    res = tmp / f"result_{abs(hash(sql)) % 100000}.json"
    res.write_text(to_json(table), encoding="utf-8")                  # dbkit 的 JSON 原样存盘
    args = ["--stage", "log", "--purpose", purpose or check["purpose"], "--sql", sql, "--result-file", str(res)]
    for flag, value in (("--kind", kind or check.get("kind", "")), ("--claim", claim or check.get("claim", "")),
                        ("--fields", ",".join(fields if fields is not None else check.get("fields", [])))):
        if value:
            args += [flag, value]
    return _ont(asset_dir, *args)


def _run_profile(asset_dir, con, work, tmp, asks=()):
    """像模型一样跑画像：profile/ 下每条语句一个文件，逐个在假库上执行（dbkit 替身，JSON），结果按编号存进 profile/results/，
    再 log-profile。记下后工具会按事实出下一批语句：循环到没有待跑的为止；然后像读到报告的问题那样用 --stage ask 问几句，再跑完。"""
    for ask in (None, *asks):
        if ask:
            r = _ont(asset_dir, "--stage", "ask", *ask)
            assert r.returncode == 0 and "已出题" in r.stdout, r.stderr + r.stdout
        for _ in range(6):
            files = sorted((work / "profile").glob("*.sql"))
            for f in files:
                sid = re.search(r"(S\d{3})", f.name).group(1)
                res = work / "profile" / "results" / f"{sid}.json"
                if not res.exists():
                    res.write_text(to_json(run_sql(con, f.read_text(encoding="utf-8"))), encoding="utf-8")
            before = len(files)
            r = _ont(asset_dir, "--stage", "log-profile", "--result-file", str(work / "profile" / "results"))
            assert r.returncode == 0, r.stderr + r.stdout
            if len(list((work / "profile").glob("*.sql"))) == before and "还没记结果的画像语句" not in r.stdout:
                break
        else:
            raise AssertionError("画像语句一直出不完")
    return r


def _run_investigation(out, con, tmp):
    """模型的调查：先跑画像并记账，再按自己的疑问逐条检查（带主张）并记账。"""
    asset_dir, work = _asset_dir(out), _work(out)
    _run_profile(asset_dir, con, work, tmp, asks=[("--null-of", "cert_no")])     # 报告问"cert_no 的空值跟着谁走"——模型问了一句
    for c in MODEL_CHECKS:
        r = _log(asset_dir, con, c, tmp)
        assert r.returncode == 0, r.stderr + r.stdout


class TestAnalyzerSide:
    """逆向技能这一侧：只负责 analyze，把资产目录打出来。"""

    def test_analyze_prints_the_asset_dir(self, analyzed):
        out, r = analyzed
        assert any(ln.startswith(f"输出目录: {_asset_dir(out).resolve()}") for ln in r.stdout.splitlines())
        assert (_asset_dir(out) / "_internal" / "knowledge_draft.json").exists()
        assert sorted(p.name for p in (_asset_dir(out) / "_internal").iterdir()) == [
            "knowledge_draft.json", "knowledge_summary.md"]

    @pytest.mark.parametrize("entry", ["evidence", "semantic"])
    def test_old_export_entries_are_gone(self, entry):
        r = subprocess.run([sys.executable, str(ANALYZER_RUN), entry, "--dir", str(FIX)],
                           capture_output=True, text=True, encoding="utf-8", timeout=60, env=ENV)
        assert r.returncode != 0 and ("Script not found" in r.stderr or "invalid choice" in r.stderr)


class TestOntologyStages:
    def test_prepare_writes_summary_skeleton_profile_and_says_what_is_next(self, analyzed):
        out, _ = analyzed
        asset_dir, work = _asset_dir(out), _work(out)
        r = _ont(asset_dir)
        assert r.returncode == 0, r.stderr
        for label in ("manual_skeleton:", "profile（画像语句，每条一个文件）:", "画像对象: dws.dwb_cust_asset_d",
                      "全景扫描（脚本做广度，只陈述事实）: 第一步 11 条已出全", "P0 → P1 → P2 → P3"):
            assert label in r.stdout, label
        assert not (work / "summary.md").exists()                        # 过程件不出 Markdown：概要打到屏幕
        assert "# 语义证据概要：DWB_CUST_ASSET_D" in r.stdout and r.stdout.count("# 语义证据概要：DWB_CUST_ASSET_D") == 1
        assert _norm_sql(_read(work / "profile.sql")) == _norm_sql(_read(EXPECTED / "profile.sql"))
        sk = json.loads(_read(work / "manual_skeleton.json"))
        assert sk["schema_version"] == "2.0" and len(sk["catalog"]["groups"]) == 3 and len(sk["catalog"]["roles"]) == 132 \
            and "confirmation" in sk["row"]
        assert "dbkit" in _read(work / "profile.sql") and "ORDER BY" not in _read(work / "profile.sql")
        nxt = r.stdout.split("下一步：")[1]
        assert "--stage check" in nxt and "log-profile" in nxt and "dbkit" in nxt and "--stage profile --run" in nxt and str(work / "manual.json") in nxt
        assert sorted(p.name for p in work.iterdir()) == ["manual_skeleton.json", "profile", "profile.sql", "profile_script.json"]
        script = json.loads(_read(work / "profile_script.json"))
        assert script["plan"] == {"upfront": 11, "must": 11, "ask": 0, "check": 0} and all(s["priority"] == 0 for s in script["statements"])
        one = sorted((work / "profile").glob("*.sql"))
        assert one and all(f.read_text(encoding="utf-8").upper().startswith("SELECT") for f in one)   # 每条语句一个文件，第一行就是 SELECT
        assert (work / "profile" / "results").is_dir()

    def test_prepare_with_scope(self, analyzed, tmp_path):
        r = _ont(_asset_dir(analyzed[0]), "--scope", "data_date = '2026-12-18'", "--dialect", "oracle")
        assert r.returncode == 0 and all("WHERE data_date = '2026-12-18'" in s["sql"] for s in
                                         ovc.build_profile_script(ov.load_dossier(_asset_dir(analyzed[0]), with_data=False),
                                                                  dialect="oracle", scope="data_date = '2026-12-18'")["statements"])

    def test_schema_needs_no_asset_and_is_the_golden_doc(self):
        r = _ont_no_asset("--stage", "schema")
        assert r.returncode == 0 and r.stdout == _read(EXPECTED / "schema.md")
        assert "dbkit" in r.stdout and "--claim" in r.stdout and "两条底线" in r.stdout

    def test_asset_dir_is_required_and_must_have_the_draft(self, out, tmp_path):
        r = _ont_no_asset("--stage", "fields")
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

    def test_fields_and_inspect(self, analyzed):
        asset_dir = _asset_dir(analyzed[0])
        r = _ont(asset_dir, "--stage", "fields", "--from", "ods_cust_info_di", "--expressions")
        assert r.returncode == 0 and "# 字段清单（筛出 8 列，共 132 列）" in r.stdout and "MAX(t.cust_name)" in r.stdout
        r = _ont(asset_dir, "--stage", "fields", "--template", "T02", "--json")
        rows = json.loads(r.stdout)
        assert len(rows) == 24 and rows[0]["name"] == "dep_bal_cur"
        r = _ont(asset_dir, "--stage", "fields", "--usage", "join")
        assert "# 字段清单（筛出 2 列，共 132 列）" in r.stdout and "下一步" not in r.stdout
        r = _ont(asset_dir, "--stage", "inspect", "--template", "T02")
        assert r.returncode == 0 and "# 模板 T02（24 列）" in r.stdout and "由你判断" in r.stdout
        assert r.stdout.count("下一步：") == 1
        r = _ont(asset_dir, "--stage", "inspect", "--field", "cust_lvl")
        assert r.returncode == 0 and "# 字段 F119：cust_lvl" in r.stdout and "- 表达式（step_2）：`CASE WHEN SUM(" in r.stdout
        assert _ont(asset_dir, "--stage", "inspect", "--search", "hold").stdout.count("is_hold_dep")
        r = _ont(asset_dir, "--stage", "inspect", "--template", "T99")
        assert r.returncode == 1 and "未找到" in r.stdout

    def test_bad_stage_is_arg_error(self, out):
        r = _ont_no_asset("--asset-dir", str(out), "--stage", "validate")
        assert r.returncode == 2 and "invalid choice" in r.stderr


class TestFullFlow:
    def test_static_manual_renders_a_draft_with_next_step(self, fresh):
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        _write_manual(out, reference_manual(ov.load_dossier(asset_dir, with_data=False)))
        r = _ont(asset_dir, "--stage", "check")
        assert r.returncode == 0, r.stderr + r.stdout
        assert "没有提醒" in r.stdout and "状态: draft" in r.stdout
        assert "log-profile --result-file" in r.stdout and '--claim "key_cnt = row_cnt"' in r.stdout   # 下一步：查数据
        r = _ont(asset_dir, "--stage", "render")
        assert r.returncode == 0 and "状态 draft" in r.stdout, r.stderr
        assert sorted(p.name for p in asset_dir.iterdir()) == [            # 交付物只有 JSON + HTML，不出 Markdown
            "_internal", "asset_manual.html", "asset_manual.json", "asset_report.html", "mapping.xlsx", "tech_design.md"]
        html = _read(_manual(out).with_suffix(".html"))
        assert "__PAYLOAD__" not in html and "资产说明书" in html and '"status": "draft"' in html
        assert "网页视图，从 JSON 渲染" in r.stdout and "JSON，唯一交付物" in r.stdout
        full = json.loads(_read(_manual(out)))
        assert full["status"] == "draft" and len(full["catalog"]["columns"]) == 132 and full["data_checks"] == [] and full["profile"] is None
        assert "向用户汇报" in r.stdout

    def test_investigation_to_verified_manual_without_touching_the_draft(self, fresh, con, tmp_path):
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        _write_manual(out, reference_manual(ov.load_dossier(asset_dir, with_data=False)))   # 先声明粒度键
        draft = asset_dir / "_internal" / "knowledge_draft.json"
        before = draft.read_bytes()
        _run_investigation(out, con, tmp_path)
        # 只读契约：记了画像和 10 笔检查，知识草稿一个字节没变；可变状态在 _internal/ontology/ 的 side-car
        assert draft.read_bytes() == before
        de = json.loads(_read(_work(out) / "data_evidence.json"))
        assert de["rows"] == 400 and len(de["checks"]) == 11 and de["checks"][3]["holds"] is False
        assert len([x for x in _read(_work(out) / "data_log.jsonl").splitlines() if x.strip()]) == 34   # 23 条画像语句（含标准检查 1、按需出题 2）+ 11 笔模型检查
        r = _ont(asset_dir, "--stage", "report")                           # 检查报告打到屏幕，不落文件
        assert r.returncode == 0 and _read(EXPECTED / "verification_report.md") in r.stdout and not (_work(out) / "verification_report.md").exists()
        prof = de["profile"]
        assert (prof["total"], prof["done"], prof["ask"], prof["check"], prof["complete"]) == (20, 20, 2, 1, True)

        # 静态版说明书：画像跑完了，但意外一条都没有下文 → 缺口，到不了已验证
        _write_manual(out, reference_manual(ov.load_dossier(asset_dir, with_data=False)))
        r = _ont(asset_dir, "--stage", "check")
        assert r.returncode == 0 and "状态: draft" in r.stdout and "意外还没有下文" in r.stdout, r.stdout
        assert sum(1 for ln in r.stdout.splitlines() if ln.startswith("- profile：意外 ")) == len(de["surprises"]) and "画像的缺口" in r.stdout
        r = _ont(asset_dir, "--stage", "profile")
        assert r.returncode == 0 and f"意外清单（{len(de['surprises'])} 条：已有下文 0 条、还没有下文 {len(de['surprises'])} 条）" in r.stdout
        assert "跑完了" in r.stdout and "画像对象: dws.dwb_cust_asset_d" in r.stdout and "下一批" not in r.stdout

        _write_manual(out, reference_manual(ov.load_dossier(asset_dir), with_data=True))
        r = _ont(asset_dir, "--stage", "check")
        assert r.returncode == 0 and "状态: verified" in r.stdout and "没有提醒" in r.stdout, r.stdout
        assert "没有缺口：画像必做的语句都有下落、意外都有下文、粒度键已被一笔成立的检查验证" in r.stdout
        assert "--stage render" in r.stdout.split("下一步：")[1]
        r = _ont(asset_dir, "--stage", "render")
        assert r.returncode == 0 and "状态 verified" in r.stdout, r.stderr
        full = json.loads(_read(_manual(out)))
        assert full["status"] == "verified" and len(full["data_checks"]) == 11 and full["rows"] == 400
        assert full["profile"]["complete"] is True and all(s["handled"] for s in full["profile"]["surprises"])
        assert _ont(asset_dir, "--stage", "summary").stdout.count("已记录 11 笔检查（成立 7｜不成立 3") == 1

    def test_log_prints_verdict_and_grain_line(self, fresh, con, tmp_path):
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        r = _log(asset_dir, con, MODEL_CHECKS[0], tmp_path)
        assert r.returncode == 0, r.stderr
        assert "已记录 C001 唯一性（cust_id, data_date） → 成立（key_cnt=400, row_cnt=400）" in r.stdout
        assert "粒度键：说明书里还没声明" in r.stdout and "evidence 里写它的编号" in r.stdout
        _write_manual(out, reference_manual(ov.load_dossier(asset_dir, with_data=False)))
        r = _ont(asset_dir, "--stage", "report")
        assert r.returncode == 0 and "粒度键（cust_id, data_date）：成立（C001）" in r.stdout
        r = _log(asset_dir, con, MODEL_CHECKS[5], tmp_path)                 # 联系电话非空：不成立
        assert "→ 不成立（null_cnt=36）" in r.stdout
        r = _log(asset_dir, con, MODEL_CHECKS[3], tmp_path)                 # 客户等级按分档规则重算：不成立
        assert "→ 不成立（diff_cnt=303）" in r.stdout
        r = _log(asset_dir, con, MODEL_CHECKS[-1], tmp_path)                # 只留证
        assert "已记录 C004 分布 → 只留证，不判" in r.stdout

    def test_log_contract_errors_exit_2(self, fresh, con, tmp_path):
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        good = f"SELECT COUNT(*) AS row_cnt FROM {T}"
        r = _log(asset_dir, con, {"sql": good, "purpose": "", "claim": "", "fields": []}, tmp_path)
        assert r.returncode == 2 and "要写目的" in r.stderr
        r = _log(asset_dir, con, MODEL_CHECKS[0], tmp_path, fields=["F999"])
        assert r.returncode == 2 and "不存在" in r.stderr
        r = _log(asset_dir, con, MODEL_CHECKS[0], tmp_path, claim="key_cnt = nothing")
        assert r.returncode == 2 and "不在结果里" in r.stderr
        r = _log(asset_dir, con, MODEL_CHECKS[0], tmp_path, claim="import os")
        assert r.returncode == 2 and "写法认不出" in r.stderr
        r = _log(asset_dir, con, MODEL_CHECKS[0], tmp_path, claim="open('x')")
        assert r.returncode == 2 and "只能写" in r.stderr
        r = _ont(asset_dir, "--stage", "log", "--purpose", "x", "--sql", good)
        assert r.returncode == 2 and "缺结果" in r.stderr
        r = _ont(asset_dir, "--stage", "log-profile", "--result", "row_cnt\n400")
        assert r.returncode == 2 and "--statement" in r.stderr                        # 内联结果要说明是哪条语句的
        r = _ont(asset_dir, "--stage", "log-profile", "--statement", "S001", "--result", "row_cnt\n400")
        assert r.returncode == 0 and "画像已记录：本次 1 条｜行数 400" in r.stdout
        assert "画像的账: 全景（必做）11 条：已记 1｜跳过 0｜待跑 10" in r.stdout and "下一批（8 条）: S002、S003、S004、S005、S006、S007、S008、S009（之后还有 2 条）" in r.stdout
        assert not (_work(out) / "data_log.jsonl").exists() is False            # 不合约的记录不落盘
        assert len([x for x in _read(_work(out) / "data_log.jsonl").splitlines() if x.strip()]) == 1

    def test_try_evaluates_without_recording(self, fresh, con, tmp_path):
        """试算：结果在本地，当场算——不落账、不占编号；恒等式和阈值两条路给不同的下一步。"""
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0

        def try_(check, claim, text=None):
            res = tmp_path / f"{abs(hash(claim)) % 1000}.json"
            res.write_text(text if text is not None else to_json(run_sql(con, check["sql"])), encoding="utf-8")
            return _ont(asset_dir, "--stage", "log", "--try", "--kind", check.get("kind", ""), "--claim", claim,
                        "--purpose", "试", "--sql", check["sql"], "--result-file", str(res))

        r = try_(MODEL_CHECKS[0], "key_cnt = row_cnt")
        assert r.returncode == 0, r.stderr + r.stdout
        assert "试算（不落账）：成立｜恒等式" in r.stdout and "数据实际：key_cnt=400, row_cnt=400" in r.stdout
        assert "实测摘要：" in r.stdout and "- 行数 1" in r.stdout and "key_cnt：最小 400｜最大 400" in r.stdout
        assert "照这个写法落账" in r.stdout
        r = try_(MODEL_CHECKS[2], "distinct(v) <= 2")                       # 探索性的猜测：阈值不成立
        assert "试算（不落账）：不成立｜阈值" in r.stdout and "distinct(v) 实际 4" in r.stdout and "改阈值" in r.stdout
        r = try_(MODEL_CHECKS[3], "diff_cnt = 0")                           # 恒等式不成立：真发现
        assert "不成立｜恒等式" in r.stdout and "恒等式不成立是真发现" in r.stdout
        r = try_(MODEL_CHECKS[2], "")                                      # 不写主张：只给实测摘要和写法建议
        assert "试算（不落账）：只留证，不判" in r.stdout and "v：A 1（25%）、B 1（25%）" in r.stdout and "n：最小 93｜最大 109" in r.stdout
        assert not (_work(out) / "data_log.jsonl").exists()                 # 一笔都没记
        r = try_(MODEL_CHECKS[0], "key_cnt = row_cnt", '{"ok": false, "error": "boom"}')
        assert r.returncode == 2 and "dbkit 报错：boom" in r.stderr
        r = try_(MODEL_CHECKS[0], "key_cnt = row_cnt", '{"ok": true, "data": [{"n": 1}], "columns": ["n"], "count": 5}')
        assert r.returncode == 2 and "截断" in r.stderr
        r = _log(asset_dir, con, MODEL_CHECKS[0], tmp_path)                # 落账走 JSON 也一样
        assert r.returncode == 0 and "已记录 C001 唯一性" in r.stdout

    def test_ask_generates_statements_on_demand(self, fresh, con, tmp_path):
        """第二档按问题出题：条件非空、两列对应——问到了才出语句，执行后报告里多出对应的小节。"""
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        _write_manual(out, reference_manual(ov.load_dossier(asset_dir, with_data=False)))
        work = _work(out)
        _run_profile(asset_dir, con, work, tmp_path)
        before = len(list((work / "profile").glob("*.sql")))
        r = _ont(asset_dir, "--stage", "ask", "--null-of", "cert_no")
        assert r.returncode == 0 and "已出题（第二档）" in r.stdout and "条件非空：cert_no 的空值跟着谁走" in r.stdout, r.stdout
        new = [f for f in (work / "profile").glob("*.sql") if re.search(r"nullby", f.read_text(encoding="utf-8") + f.name)]
        assert 0 < len(new) <= 2 and len(list((work / "profile").glob("*.sql"))) == before + len(new)
        for f in new:
            sid = re.search(r"(S\d{3})", f.name).group(1)
            (work / "profile" / "results" / f"{sid}.json").write_text(to_json(run_sql(con, f.read_text(encoding="utf-8"))), encoding="utf-8")
        r = _ont(asset_dir, "--stage", "log-profile", "--result-file", str(work / "profile" / "results"))
        assert r.returncode == 0, r.stderr + r.stdout
        report = _ont(asset_dir, "--stage", "profile").stdout            # 画像报告打到屏幕
        assert "### 条件非空（按需出题的结果）" in report and "cert_no 跟着 cust_type 走：=P 时 0% 为空（201 行）；=C 时 100% 为空（199 行）" in report
        assert "cert_no 的空值跟着 cust_type 走" in report and "--null-of cert_no" not in report     # 问过了就不再问
        r = _ont(asset_dir, "--stage", "ask", "--null-of", "cert_no")
        assert "问过了" in r.stdout and len(list((work / "profile").glob("*.sql"))) == before + len(new)
        r = _ont(asset_dir, "--stage", "ask", "--null-of", "cust_name")
        assert r.returncode == 2 and "不是时有时无的列" in r.stderr
        r = _ont(asset_dir, "--stage", "ask", "--pair", "cust_lvl")
        assert r.returncode == 2 and "要给两列" in r.stderr
        r = _ont(asset_dir, "--stage", "ask", "--pair", "cust_lvl,cust_type_name")
        pair = [f for f in (work / "profile").glob("*.sql") if "pair" in f.name]
        assert r.returncode == 0 and len(pair) == 1
        sid = re.search(r"(S\d{3})", pair[0].name).group(1)
        (work / "profile" / "results" / f"{sid}.json").write_text(to_json(run_sql(con, pair[0].read_text(encoding="utf-8"))), encoding="utf-8")
        assert _ont(asset_dir, "--stage", "log-profile", "--result-file", str(work / "profile" / "results")).returncode == 0
        assert "cust_lvl → cust_type_name（不是一对一）" in _ont(asset_dir, "--stage", "profile").stdout
        assert json.loads(_read(work / "asks.json")) == [{"kind": "null_of", "fields": ["F006"]}, {"kind": "pair", "fields": ["F119", "F005"]}]

    def test_report_without_any_record(self, fresh):
        _, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        r = _ont(asset_dir, "--stage", "report")
        assert r.returncode == 0 and "已重判 0 笔检查" in r.stdout and "还没有记录任何数据检查" in r.stdout
        assert "- 画像：没记画像" in r.stdout and not (_work(asset_dir.parent) / "verification_report.md").exists()


class TestScriptDrivenProfile:
    """`--stage profile --run`：脚本当库用驱动 dbkit（内网的用法：from dbkit import connect），用本地替身在 sqlite 假库上真走一遍——
    进程池并发、每进程一个 client、结果照 dbkit 的格式原子落盘、自动记账、全景第二步自动接上、有结果的不重跑、
    传输层失败才重试、SQL 错误就是错（退出码 1）、没装 dbkit 说清楚（退出码 2）。"""

    STANDIN = ONT_FIX / "dbkit_standin"

    def _run(self, asset_dir, log: Path, *args, flaky=0, standin=True, crash_workers=False):
        """像模型一样调 --run：PYTHONPATH 里放上 dbkit 替身（standin=False 就是没装 dbkit 的机器），attempts 记到 log。"""
        e = {**ENV, "PYTHONPATH": (str(self.STANDIN) + os.pathsep if standin else "") + ENV.get("PYTHONPATH", ""),
             "DBKIT_STANDIN_LOG": str(log)}
        e.pop("DBKIT_STANDIN_FLAKY", None)
        if flaky:
            e["DBKIT_STANDIN_FLAKY"] = str(flaky)
        if crash_workers:
            e["DBKIT_STANDIN_CRASH_WORKERS"] = "1"
        log.parent.mkdir(parents=True, exist_ok=True)
        return subprocess.run([sys.executable, str(ONTOLOGY_RUN), "--asset-dir", str(asset_dir), "--stage", "profile", "--run", *args],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300, env=e)

    @staticmethod
    def _attempts(log: Path) -> list:
        return [ln.split("|") for ln in log.read_text(encoding="utf-8").splitlines() if ln.strip()] if log.exists() else []

    def test_run_drives_dbkit_as_a_library_until_nothing_is_pending(self, fresh, tmp_path):
        out, asset_dir = fresh
        work, log = _work(out), tmp_path / "attempts.log"
        r = self._run(asset_dir, log, "--env", "uat", "--conn", "cx1")
        assert r.returncode == 0, r.stderr + r.stdout
        assert "第 1 轮：11 条（S001、S002、S003、S004、S005、S006、S007、S008、S009、S010、S011），4 路并发" in r.stdout
        assert "第 2 轮：9 条（S012、S013、S020、S014、S015、S016、S017、S018、S019）" in r.stdout        # 第一步记完，第二步自动接上
        assert "全景（必做）20 条：已记 20｜跳过 0｜待跑 0｜完成度 100%（跑完了）" in r.stdout and "[失败]" not in r.stdout
        assert "下一步" in r.stdout and "全景跑完了：读" in r.stdout and r.stderr.strip() == "", r.stderr
        files = sorted((work / "profile" / "results").glob("*.json"))
        assert [f.name for f in files] == [f"S{i:03d}.json" for i in range(1, 21)] and not list((work / "profile" / "results").glob("*.part"))
        doc = json.loads(files[0].read_text(encoding="utf-8"))                     # 照 dbkit 的格式落盘
        assert {"ok", "data", "count", "sql", "conn", "elapsed_ms", "columns"} <= set(doc) and doc["ok"] is True
        assert doc["data"] == [{"row_cnt": 400}] and doc["columns"] == ["row_cnt"] and doc["conn"] == "uat/cx1"
        attempts = self._attempts(log)
        assert {a[1] for a in attempts} == {"uat"} and {a[2] for a in attempts} == {"cx1"}   # --env / --conn 传给了 connect
        assert len({a[0] for a in attempts}) >= 3                                          # 真的开了子进程（每进程一个 client）
        assert sum(1 for a in attempts if a[3] == "ok") == 20

    def test_rerun_skips_results_that_already_exist(self, fresh, tmp_path):
        """中断了再跑接着来：上次落了盘没记账的结果先记上，不再重跑。"""
        out, asset_dir = fresh
        log = tmp_path / "a.log"
        assert self._run(asset_dir, log).returncode == 0
        n = len(self._attempts(log))
        for f in (_work(out) / "data_log.jsonl", _work(out) / "data_evidence.json"):        # 落了盘、还没来得及记账
            f.unlink()
        log2 = tmp_path / "b.log"
        r = self._run(asset_dir, log2)
        assert r.returncode == 0 and "第 " not in r.stdout, r.stdout                       # 没有待跑的，一条都没重跑
        assert "全景（必做）20 条：已记 20｜跳过 0｜待跑 0" in r.stdout and self._attempts(log2) == [] and n == 40

    def test_batch_caps_each_round(self, fresh, tmp_path):
        out, asset_dir = fresh
        r = self._run(asset_dir, tmp_path / "a.log", "--batch", "3", "--workers", "2")
        assert r.returncode == 0, r.stderr + r.stdout
        rounds = [ln for ln in r.stdout.splitlines() if ln.startswith("第 ")]
        assert len(rounds) == 7 and all("3 条" in ln or "2 条" in ln for ln in rounds) and "2 路并发" in rounds[0]
        assert "全景（必做）20 条：已记 20" in r.stdout

    def test_ask_statements_are_run_too(self, fresh, tmp_path):
        out, asset_dir = fresh
        assert self._run(asset_dir, tmp_path / "a.log").returncode == 0
        r = _ont(asset_dir, "--stage", "ask", "--null-of", "cert_no")
        assert r.returncode == 0 and "已出题" in r.stdout
        r2 = self._run(asset_dir, tmp_path / "b.log")
        assert r2.returncode == 0 and "第 1 轮：2 条（S021、S022）" in r2.stdout and "[成功] S021" in r2.stdout, r2.stdout
        r3 = _ont(asset_dir, "--stage", "profile")
        assert "待跑 0" in r3.stdout and "全景跑完了" in r3.stdout

    def test_sql_errors_are_not_retried_and_the_run_exits_1(self, fresh, tmp_path):
        out, asset_dir = fresh
        assert _ont(asset_dir, "--table", "dws.no_such_table").returncode == 0
        log = tmp_path / "a.log"
        r = self._run(asset_dir, log, "--workers", "1")
        assert r.returncode == 1
        assert r.stdout.count("[失败] S0") == 11 and "no such table: dws.no_such_table" in r.stdout
        assert "没跑成 11 条（账上仍是待跑，不编结果）" in r.stderr and "--skip 编号 --reason" in r.stderr and r.stderr.count("[失败] S0") == 11
        assert "画像还没有任何结果记下" in r.stdout                                             # 下一步不谎称"全景跑完了"
        attempts = self._attempts(log)
        assert sum(1 for a in attempts if a[3] == "error") == 11 and not any(a[3] == "flaky" for a in attempts)   # SQL 错不重试
        doc = json.loads((_work(out) / "profile" / "results" / "S001.json").read_text(encoding="utf-8"))
        assert doc["ok"] is False and doc["data"] == [] and doc["count"] == 0 and "no such table" in doc["error"]
        ledger = ovc.statement_ledger(ov.load_dossier(asset_dir))
        assert ledger["pending"] == [f"S{i:03d}" for i in range(1, 12)] and not ledger["complete"]

    def test_transport_failures_are_retried(self, fresh, tmp_path):
        out, asset_dir = fresh
        log = tmp_path / "a.log"
        r = self._run(asset_dir, log, "--workers", "1", flaky=2)
        assert r.returncode == 0 and "全景（必做）20 条：已记 20" in r.stdout, r.stderr + r.stdout
        assert sum(1 for a in self._attempts(log) if a[3] == "flaky") == 2 and sum(1 for a in self._attempts(log) if a[3] == "ok") == 20

    def test_when_worker_processes_die_it_falls_back_to_sequential(self, fresh, tmp_path):
        """子进程起不来 / 中途被杀（沙箱、内存）：进程池整体坏掉，剩下的改在本进程里串行跑，照样跑完。"""
        out, asset_dir = fresh
        log = tmp_path / "a.log"
        r = self._run(asset_dir, log, crash_workers=True)
        assert r.returncode == 0 and "全景（必做）20 条：已记 20" in r.stdout, r.stderr + r.stdout
        assert "子进程没返回" in r.stdout and "改在本进程里串行跑" in r.stdout and "[失败]" not in r.stdout
        assert len({a[0] for a in self._attempts(log)}) == 1                     # 最后都是本进程跑的

    def test_without_dbkit_it_says_so_and_exits_2(self, fresh, tmp_path):
        out, asset_dir = fresh
        r = self._run(asset_dir, tmp_path / "a.log", standin=False)
        assert r.returncode == 2 and "没有 dbkit 这个库" in r.stderr and "--stage log-profile" in r.stderr and r.stdout == ""
        assert not list((_work(out) / "profile" / "results").glob("*.json"))


class TestRemindersDoNotBlock:
    def test_gaps_are_listed_and_the_manual_still_renders(self, fresh):
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        manual = reference_manual(ov.load_dossier(asset_dir, with_data=False))
        manual["catalog"]["groups"] = manual["catalog"]["groups"][1:]            # 漏掉一个族 → 两列没归族
        manual["row"]["kind"] = "快照表"
        _write_manual(out, manual)
        r = _ont(asset_dir, "--stage", "check")
        assert r.returncode == 0, r.stdout
        assert "缺口 1 条（改了才能到已验证）" in r.stdout and "2 列没有归进任何族：F001 cust_id、F128 data_date" in r.stdout
        assert "提醒 1 条（不影响出稿）" in r.stdout and "状态: draft" in r.stdout
        assert "按上面的「缺口」改 manual.json" in r.stdout
        r = _ont(asset_dir, "--stage", "render")
        assert r.returncode == 0 and "缺口 1｜提醒 1" in r.stdout
        full = json.loads(_read(_manual(out)))
        assert full["status"] == "draft" and [g["where"] for g in full["notes"]["gaps"]] == ["catalog.groups"] and full["row"]["one_sentence"]

    def test_data_without_checks_is_a_reminder_not_a_rejection(self, fresh):
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        manual = reference_manual(ov.load_dossier(asset_dir, with_data=False))
        manual["row"]["confirmation"] = "data"                      # 没查过数据就说数据验证过
        _write_manual(out, manual)
        r = _ont(asset_dir, "--stage", "check")
        assert r.returncode == 0 and "- row：写了 data（数据验证过），但 evidence 里没有引用有结论的检查" in r.stdout
        assert r.stdout.count("状态: draft") == 1
        assert _ont(asset_dir, "--stage", "render").returncode == 0

    def test_refuted_grain_keeps_draft_and_says_what_to_do(self, fresh, tmp_path):
        """查了、但数据说粒度键不唯一：状态停在草稿，下一步指向改粒度键。"""
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        con = make_db(dup=True)
        _write_manual(out, reference_manual(ov.load_dossier(asset_dir, with_data=False)))
        r = _log(asset_dir, con, MODEL_CHECKS[0], tmp_path)
        assert "→ 不成立（key_cnt=400, row_cnt=402）" in r.stdout and "粒度键（cust_id, data_date）：不成立（C001）" in r.stdout
        assert "C001 不成立（恒等式）——数据实际：key_cnt=400, row_cnt=402。恒等式不成立是真发现" in r.stdout and "① 数据就是这样" in r.stdout
        r = _ont(asset_dir, "--stage", "check")
        assert r.returncode == 0 and "C001 不成立（数据实际：key_cnt=400, row_cnt=402）还没有下文" in r.stdout
        assert "粒度键被数据否证：回头改 row.grain_fields" in r.stdout and "状态: draft" in r.stdout
        assert _ont(asset_dir, "--stage", "render").returncode == 0
        gaps = json.loads(_read(_manual(out)))["notes"]["gaps"]
        assert [g["where"] for g in gaps] == ["data_evidence"] and gaps[0]["message"].startswith("C001 不成立")   # 缺口 = C001 没有下文

    def test_skeleton_renders_with_all_columns_listed_as_gap(self, fresh):
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        import shutil
        shutil.copy(_work(out) / "manual_skeleton.json", _work(out) / "manual.json")
        r = _ont(asset_dir, "--stage", "check")
        assert r.returncode == 0 and "缺口 5 条" in r.stdout and "120 列没有归进任何族" in r.stdout
        r = _ont(asset_dir, "--stage", "render")
        assert r.returncode == 0 and "缺口 5｜提醒 4" in r.stdout
        full = json.loads(_read(_manual(out)))
        assert full["status"] == "draft" and len(full["notes"]["gaps"]) == 5 and full["catalog"]["groups"][0]["name"] == "技术列"
        cols = {c["name"]: c for c in full["catalog"]["columns"]}
        assert cols["cust_id"]["type"] == "VARCHAR(64)" and cols["cust_id"]["role"] == "relation" and cols["cust_id"]["lineage_kind"] == "pass_through"
        assert cols["del_flag"]["comment"] == "删除标志" and cols["del_flag"]["role"] == "audit" and cols["del_flag"]["lineage_kind"] == "constant"

    def test_manual_path_and_broken_manual(self, fresh, tmp_path):
        out, asset_dir = fresh
        assert _ont(asset_dir).returncode == 0
        manual_path = tmp_path / "my_manual.json"
        manual_path.write_text(json.dumps(reference_manual(ov.load_dossier(asset_dir, with_data=False)),
                                          ensure_ascii=False), encoding="utf-8")
        r = _ont(asset_dir, "--stage", "check", "--manual", str(manual_path))
        assert r.returncode == 0 and "没有提醒" in r.stdout
        r = _ont(asset_dir, "--stage", "render")
        assert r.returncode == 2 and "找不到说明书" in r.stderr and "manual_skeleton.json" in r.stderr
        (_work(out) / "manual.json").write_text("{not json", encoding="utf-8")
        r = _ont(asset_dir, "--stage", "render")
        assert r.returncode == 1 and "不是合法 JSON" in r.stderr
        (_work(out) / "manual.json").write_text("[]", encoding="utf-8")
        assert _ont(asset_dir, "--stage", "check").returncode == 1
