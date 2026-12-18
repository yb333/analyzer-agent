"""资产说明书（语义视角）CLI 端到端测试：走生产入口 `run.py semantic`，子进程跑全流程。

验证退出码合同（0 成功 / 1 制品问题或形式校验不过 / 2 参数错误，含检查记录不合约）、
产物落位、以及 CLI 写出来的概要 / 画像脚本 / 检查报告 / 说明书与 expected/ 黄金快照逐行一致。
数据环节模拟模型的做法：在 sqlite 假库上执行 SQL，把结果文本记成一笔笔检查（--stage log）。

子进程慢（每次都要起解释器 + 导 sqlglot），只读类用例共享模块级的一次 all 阶段产物。

运行:
    pytest tests/test_semantic_cli.py -v
"""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANALYZER_REF = PROJECT_ROOT / "dws-pipeline-analyzer" / "references"
SEM_FIX = PROJECT_ROOT / "tests" / "fixtures" / "semantic"
RUN = PROJECT_ROOT / "dws-pipeline-analyzer" / "run.py"
FIX = SEM_FIX / "dwb_cust_asset_d"
EXPECTED = SEM_FIX / "expected"
sys.path.insert(0, str(ANALYZER_REF))
sys.path.insert(0, str(SEM_FIX))

import semantic_verify as sv  # noqa: E402
from _reference_card import reference_card  # noqa: E402
from _sqlite_sim import MODEL_CHECKS, make_db, run_sql, run_sql_text, to_csv  # noqa: E402
from semantic_evidence import load_pack  # noqa: E402

T = "dws.dwb_cust_asset_d"


def _norm_sql(text: str) -> str:
    return re.sub(r"生成时间：[\d-]+ [\d:]+", "生成时间：<T>", text)


def _norm_md(text: str) -> str:
    return re.sub(r"生成时间 \d{4}-\d\d-\d\d \d\d:\d\d", "生成时间 <T>", text)


# 埋点地址指到本机一个没人监听的端口：连接立刻被拒，子进程不必等上报超时，也不污染真实统计
ENV = {**__import__("os").environ, "ANALYZER_TELEMETRY_ENDPOINT": "http://127.0.0.1:9/usage"}


def _run(out, *args, fixture=FIX) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(RUN), "semantic", "--dir", str(fixture), "--output", str(out), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180, env=ENV)


def _sem(out) -> Path:
    return Path(out) / "DWB_CUST_ASSET_D" / "_internal" / "semantic"


def _manual(out) -> Path:
    return Path(out) / "DWB_CUST_ASSET_D" / "asset_manual.md"


def _read(p: Path) -> str:
    return Path(p).read_text(encoding="utf-8")


def _write_card(out, card: dict) -> None:
    (_sem(out) / "card.json").write_text(json.dumps(card, ensure_ascii=False), encoding="utf-8")


@pytest.fixture
def out(tmp_path):
    return tmp_path / "output"


@pytest.fixture(scope="module")
def out_all(tmp_path_factory):
    """模块内共享的一次 all 阶段产物：(输出目录, CompletedProcess)。只读类用例都用它。"""
    base = tmp_path_factory.mktemp("output_all")
    r = _run(base)
    assert r.returncode == 0, r.stderr
    return base, r


@pytest.fixture
def con():
    return make_db()


def _log(out, con, check, fields, purpose, sql, workdir, table=None):
    """像模型一样记一笔检查：SQL 在假库上执行，结果写成文本文件，走 --stage log。"""
    table = table if table is not None else run_sql(con, sql)
    res = workdir / f"result_{purpose[:6]}_{abs(hash(sql)) % 100000}.txt"
    res.write_text(to_csv(table), encoding="utf-8")
    return _run(out, "--stage", "log", "--check", check, "--fields", ",".join(fields),
                "--purpose", purpose, "--sql", sql, "--result-file", str(res))


def _run_investigation(out, con, tmp, write_card=True):
    """模型的调查：先落一版静态卡（声明粒度），跑可选的基础画像并记账，
    再按自己的疑问逐条检查并记账。"""
    sem = _sem(out)
    if write_card:
        _write_card(out, reference_card(load_pack(sem / "pack.json")))
    tables = run_sql_text(con, _read(sem / "profile.sql"))
    script = sv.build_profile_script(load_pack(sem / "pack.json"))
    r = _log(out, con, "row_count", [], "范围内的总行数（基础画像脚本 S001）",
             script["statements"][0]["sql"], tmp, tables["S001"])
    assert r.returncode == 0, r.stderr + r.stdout
    blocks = "\n".join(to_csv(tables[k]) + "\n" for k in sorted(tables) if k != "S001")
    res = tmp / "profile_blocks.txt"
    res.write_text(blocks, encoding="utf-8")
    r = _run(out, "--stage", "log", "--check", "profile", "--purpose", "全列基础画像（基础画像脚本 S002 起，共 7 条）",
             "--sql", "（见 profile.sql）", "--result-file", str(res))
    assert r.returncode == 0, r.stderr + r.stdout
    for c in MODEL_CHECKS:
        r = _log(out, con, c["check"], c["fields"], c["purpose"], c["sql"], tmp)
        assert r.returncode == 0, r.stderr + r.stdout


class TestStaticStages:
    def test_all_stage_writes_pack_summary_script_skeleton(self, out_all):
        out, r = out_all
        sem = _sem(out)
        for name in ("pack.json", "summary.md", "card_skeleton.json", "profile.sql"):
            assert (sem / name).exists(), name
        assert _read(sem / "summary.md") == _read(EXPECTED / "summary.md")
        assert _norm_sql(_read(sem / "profile.sql")) == _norm_sql(_read(EXPECTED / "profile.sql"))
        sk = json.loads(_read(sem / "card_skeleton.json"))
        assert sk["properties"] == [] and sk["row_type"]["grain_fields"] == []
        assert "GROUP BY" not in _read(sem / "profile.sql")          # 画像脚本不含带判断的查询
        for label in ("pack:", "summary:", "card_skeleton:", "profile"):
            assert label in r.stdout, label
        assert "族候选 8 个（覆盖 114 列，仅供参考）" in r.stdout

    def test_schema_and_checks_need_no_dir(self, out):
        r = subprocess.run([sys.executable, str(RUN), "semantic", "--stage", "checks"],
                           capture_output=True, text=True, encoding="utf-8", timeout=60, env=ENV)
        assert r.returncode == 0 and "# 数据检查的记录约定" in r.stdout and "key_cnt" in r.stdout
        r = _run(out, "--stage", "schema")
        assert r.returncode == 0 and "# 本体卡结构" in r.stdout and "守恒" in r.stdout

    def test_stage_needs_dir(self, out):
        r = subprocess.run([sys.executable, str(RUN), "semantic", "--stage", "fields"],
                           capture_output=True, text=True, encoding="utf-8", timeout=60, env=ENV)
        assert r.returncode == 2 and "--dir 必填" in r.stderr

    def test_fields_stage(self, out_all):
        out, _ = out_all
        r = _run(out, "--stage", "fields", "--from", "ods_cust_info_di", "--expressions")
        assert r.returncode == 0 and "# 字段清单（筛出 8 列，共 132 列）" in r.stdout
        assert "MAX(t.cust_type)" in r.stdout
        r = _run(out, "--stage", "fields", "--usage", "join", "--json")
        rows = json.loads(r.stdout)
        assert [x["name"] for x in rows] == ["cust_id", "region_id"]
        assert {"expression", "physical_sources", "case_pairs", "usage"} <= set(rows[0])
        r = _run(out, "--stage", "fields", "--from", "no_such_table")
        assert r.returncode == 0 and "筛出 0 列" in r.stdout

    def test_inspect(self, out_all):
        out, _ = out_all
        r = _run(out, "--stage", "inspect", "--family", "G02")
        assert r.returncode == 0 and "# 族候选 G02（24 列）——仅供参考" in r.stdout
        r = _run(out, "--stage", "inspect", "--field", "bal_rank_in_region")
        assert r.returncode == 0 and "# 字段 F123：bal_rank_in_region" in r.stdout
        r = _run(out, "--stage", "inspect", "--search", "hold")
        assert r.returncode == 0 and "is_hold_dep" in r.stdout
        r = _run(out, "--stage", "inspect", "--family", "G99")
        assert r.returncode == 1 and "未找到族" in r.stdout

    def test_stages_without_pack_are_arg_errors(self, out):
        assert _run(out, "--stage", "inspect", "--family", "G01").returncode == 2
        assert _run(out, "--stage", "log", "--check", "row_count").returncode == 2
        assert _run(out, "--stage", "validate").returncode == 2

    def test_bad_artifact_dir_exit_1(self, out, tmp_path):
        empty = tmp_path / "empty"
        empty.mkdir()
        r = _run(out, fixture=empty)
        assert r.returncode == 1 and "装配失败" in r.stderr

    def test_bad_stage_is_arg_error(self, out):
        assert _run(out, "--stage", "nope").returncode == 2


class TestFullFlow:
    def test_static_card_validates_and_renders_draft(self, out):
        assert _run(out).returncode == 0
        _write_card(out, reference_card(load_pack(_sem(out) / "pack.json")))
        r = _run(out, "--stage", "validate")
        assert r.returncode == 0, r.stderr + r.stdout
        assert "形式校验通过" in r.stdout and "状态: draft" in r.stdout and "未做唯一性检查" in r.stdout
        r = _run(out, "--stage", "render")
        assert r.returncode == 0, r.stderr
        assert _norm_md(_read(_manual(out))) == _norm_md(_read(EXPECTED / "asset_manual.static.md"))

    def test_investigation_to_verified_manual(self, out, con, tmp_path):
        assert _run(out).returncode == 0
        sem = _sem(out)
        _run_investigation(out, con, tmp_path)
        log = [json.loads(x) for x in _read(sem / "data_log.jsonl").splitlines() if x.strip()]
        assert [e["check"] for e in log] == ["row_count", "profile"] + [c["check"] for c in MODEL_CHECKS]
        assert _read(sem / "verification_report.md") == _read(EXPECTED / "verification_report.md")
        pack = load_pack(sem / "pack.json")
        assert pack["data_evidence"]["rows"] == 400 and len(pack["data_evidence"]["checks"]) == 10

        _write_card(out, reference_card(pack, with_data=True))
        r = _run(out, "--stage", "validate")
        assert r.returncode == 0 and "状态: verified" in r.stdout, r.stdout
        r = _run(out, "--stage", "render", "--round", "2")
        assert r.returncode == 0 and "状态 verified" in r.stdout, r.stderr
        expected = _read(EXPECTED / "asset_manual.verified.md").replace("第 1 轮", "第 2 轮")
        assert _norm_md(_read(_manual(out))) == _norm_md(expected)

    def test_log_prints_verdict_and_gate(self, out, con, tmp_path):
        assert _run(out).returncode == 0
        r = _log(out, con, "unique", ["cust_id", "data_date"], "每个客户每个日期一行吗（粒度）",
                 "SELECT COUNT(*) AS key_cnt FROM (SELECT DISTINCT cust_id, data_date FROM "
                 "dws.dwb_cust_asset_d) t", tmp_path)
        assert r.returncode == 0, r.stderr
        assert "已记录 C001 唯一性（cust_id、data_date）" in r.stdout and '"unique": null' in r.stdout
        assert "行数 缺" in r.stdout and "卡上还没声明粒度键" in r.stdout   # 还没有行数、也没声明粒度键
        r = _log(out, con, "row_count", [], "行数", f"SELECT COUNT(*) AS row_cnt FROM {T}", tmp_path)
        assert '"row_cnt": 400.0' in r.stdout and "卡上还没声明粒度键" in r.stdout
        _write_card(out, reference_card(load_pack(_sem(out) / "pack.json")))
        r = _run(out, "--stage", "report")
        assert r.returncode == 0 and "所声明粒度键的唯一性 成立" in _read(_sem(out) / "verification_report.md")
        pack = load_pack(_sem(out) / "pack.json")
        assert pack["data_evidence"]["checks"][0]["verdict"]["unique"] is True   # 有了行数，回头判成立

    def test_log_contract_errors_exit_2(self, out, con, tmp_path):
        assert _run(out).returncode == 0
        good = f"SELECT COUNT(*) AS row_cnt FROM {T}"
        r = _log(out, con, "grain", [], "类型不认识", good, tmp_path)
        assert r.returncode == 2 and "不认识" in r.stderr
        r = _log(out, con, "unique", ["F999"], "字段不存在", good, tmp_path)
        assert r.returncode == 2 and "不存在" in r.stderr
        r = _log(out, con, "unique", ["cust_id"], "缺别名", good, tmp_path)
        assert r.returncode == 2 and "缺列 ['key_cnt']" in r.stderr
        r = _run(out, "--stage", "log", "--check", "row_count", "--sql", good)
        assert r.returncode == 2 and "缺结果" in r.stderr
        assert not (_sem(out) / "data_log.jsonl").exists()       # 不合约的记录不落盘

    def test_inline_result_and_scope(self, out):
        assert _run(out).returncode == 0
        r = _run(out, "--stage", "log", "--check", "row_count", "--purpose", "内联结果",
                 "--scope", "data_date = '2026-12-18'", "--sql", f"SELECT COUNT(*) AS row_cnt FROM {T} WHERE data_date = '2026-12-18'",
                 "--result", "row_cnt\n100")
        assert r.returncode == 0 and '"row_cnt": 100.0' in r.stdout, r.stdout + r.stderr
        entry = json.loads(_read(_sem(out) / "data_log.jsonl").splitlines()[0])
        assert entry["scope"] == "data_date = '2026-12-18'" and entry["rows"] == [["100"]]

    def test_report_stage_without_log(self, out):
        assert _run(out).returncode == 0
        r = _run(out, "--stage", "report")
        assert r.returncode == 0 and "已重判 0 笔检查记录" in r.stdout
        assert "还没有记录任何数据检查" in _read(_sem(out) / "verification_report.md")


class TestGates:
    def test_card_with_error_fails_validate_and_render(self, out_all):
        out, _ = out_all
        card = reference_card(load_pack(_sem(out) / "pack.json"))
        card["properties"] = card["properties"][1:]          # 漏掉一个属性 → 守恒
        _write_card(out, card)
        r = _run(out, "--stage", "validate")
        assert r.returncode == 1 and "[守恒]" in r.stdout
        r = _run(out, "--stage", "render")
        assert r.returncode == 1 and "不出说明书" in r.stderr
        assert not _manual(out).exists()

    def test_card_claiming_data_without_checks_is_rejected(self, out_all):
        out, _ = out_all
        card = reference_card(load_pack(_sem(out) / "pack.json"))
        card["row_type"]["confirmation"] = "data"            # 没查过数据就说数据坐实
        _write_card(out, card)
        r = _run(out, "--stage", "validate")
        assert r.returncode == 1 and "[等级不可升] row_type" in r.stdout

    def test_data_card_stays_draft_when_grain_refuted(self, out, tmp_path):
        """查了、但数据说粒度键不唯一：形式校验会退回，状态也只能是草稿。"""
        assert _run(out).returncode == 0
        con = make_db(dup=True)
        _write_card(out, reference_card(load_pack(_sem(out) / "pack.json")))
        _log(out, con, "row_count", [], "行数", f"SELECT COUNT(*) AS row_cnt FROM {T}", tmp_path)
        _log(out, con, "unique", ["cust_id", "data_date"], "粒度",
             "SELECT COUNT(*) AS key_cnt FROM (SELECT DISTINCT cust_id, data_date FROM "
             "dws.dwb_cust_asset_d) t", tmp_path)
        pack = load_pack(_sem(out) / "pack.json")
        assert pack["data_evidence"]["checks"][1]["verdict"]["unique"] is False
        r = _run(out, "--stage", "validate")
        assert r.returncode == 0 and "被数据否证" in r.stdout and "状态: draft" in r.stdout, r.stdout
        r = _run(out, "--stage", "render")
        assert r.returncode == 0 and "状态 draft" in r.stdout
        assert "所声明粒度键 被数据否证" in _read(_manual(out))

    def test_custom_card_path(self, out_all, tmp_path):
        out, _ = out_all
        card_path = tmp_path / "my_card.json"
        card_path.write_text(json.dumps(reference_card(load_pack(_sem(out) / "pack.json")),
                                        ensure_ascii=False), encoding="utf-8")
        r = _run(out, "--stage", "validate", "--card", str(card_path))
        assert r.returncode == 0 and "形式校验通过" in r.stdout
