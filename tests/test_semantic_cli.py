"""资产说明书（语义视角）CLI 端到端测试：走生产入口 `run.py semantic`，子进程跑全流程。

验证退出码合同（0 成功 / 1 制品问题或校验不过 / 2 参数错误）、产物落位、
以及 CLI 写出来的概要 / 脚本 / 报告 / 说明书与 expected/ 黄金快照逐行一致。
数据环节用 sqlite 假库执行 CLI 落盘的 .sql（默认 dws 方言）。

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
from _sqlite_sim import make_db, run_sql_text  # noqa: E402
from semantic_evidence import load_pack  # noqa: E402


def _norm_sql(text: str) -> str:
    return re.sub(r"生成时间：[\d-]+ [\d:]+", "生成时间：<T>", text)


def _norm_md(text: str) -> str:
    return re.sub(r"生成时间 \d{4}-\d\d-\d\d \d\d:\d\d", "生成时间 <T>", text)


def _run(out, *args, fixture=FIX) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(RUN), "semantic", "--dir", str(fixture), "--output", str(out), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)


def _sem(out) -> Path:
    return Path(out) / "DWB_CUST_ASSET_D" / "_internal" / "semantic"


def _manual(out) -> Path:
    return Path(out) / "DWB_CUST_ASSET_D" / "asset_manual.md"


def _read(p: Path) -> str:
    return Path(p).read_text(encoding="utf-8")


def _write_card(out, card: dict, name="card.json") -> None:
    (_sem(out) / name).write_text(json.dumps(card, ensure_ascii=False), encoding="utf-8")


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


def _execute_written_script(con, sem: Path, kind: str) -> None:
    """像模型一样：执行 CLI 落盘的脚本，把结果如实转录回结果文件。"""
    template = json.loads(_read(sem / f"{kind}_results.json"))
    results = run_sql_text(con, _read(sem / f"{kind}.sql"), template)
    bad = {k: v["error"] for k, v in results["statements"].items() if v["status"] != "ok"}
    assert not bad, bad
    (sem / f"{kind}_results.json").write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")


class TestStaticStages:
    def test_all_stage_writes_pack_summary_script_template(self, out_all):
        out, r = out_all
        sem = _sem(out)
        for name in ("pack.json", "summary.md", "card_template.json", "profile.sql", "profile_results.json"):
            assert (sem / name).exists(), name
        assert _read(sem / "summary.md") == _read(EXPECTED / "summary.md")
        assert _norm_sql(_read(sem / "profile.sql")) == _norm_sql(_read(EXPECTED / "profile.sql"))
        pack = load_pack(sem / "pack.json")
        n_expected = (1 + (len(pack["fields"]) + sv.PROFILE_CHUNK - 1) // sv.PROFILE_CHUNK
                      + len(pack["skeleton"]["identity_candidates"])
                      + len(sv.categorical_candidates(pack)))
        tpl = json.loads(_read(sem / "profile_results.json"))
        assert n_expected == 29 and len(tpl["statements"]) == 29   # 1 行数 + 7 列块 + 3 粒度 + 18 分类
        assert all(v["status"] == "pending" for v in tpl["statements"].values())
        for label in ("pack:", "summary:", "card_template:", "profile:", "profile_results:"):
            assert label in r.stdout, label
        assert "族 8 个（覆盖 114 列）+ 例外 18 列" in r.stdout

    def test_pack_stage_only(self, out):
        r = _run(out, "--stage", "pack")
        assert r.returncode == 0, r.stderr
        assert (_sem(out) / "pack.json").exists() and not (_sem(out) / "profile.sql").exists()

    def test_schema(self, out):
        r = _run(out, "--stage", "schema")
        assert r.returncode == 0 and "# 本体卡结构" in r.stdout and "守恒" in r.stdout

    def test_inspect(self, out_all):
        out, _ = out_all
        r = _run(out, "--stage", "inspect", "--family", "G02")
        assert r.returncode == 0 and "# 族 G02（24 列）" in r.stdout
        r = _run(out, "--stage", "inspect", "--field", "bal_rank_in_region")
        assert r.returncode == 0 and "# 字段 F123：bal_rank_in_region" in r.stdout
        r = _run(out, "--stage", "inspect", "--family", "G99")
        assert r.returncode == 1 and "未找到族" in r.stdout

    def test_inspect_without_pack_is_arg_error(self, out):
        r = _run(out, "--stage", "inspect", "--family", "G01")
        assert r.returncode == 2 and "找不到证据包" in r.stderr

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
        assert "形式校验通过" in r.stdout and "状态: draft" in r.stdout and "必验项未齐" in r.stdout
        r = _run(out, "--stage", "render")
        assert r.returncode == 0, r.stderr
        assert _norm_md(_read(_manual(out))) == _norm_md(_read(EXPECTED / "asset_manual.static.md"))

    def test_profile_scope_and_dialect(self, out):
        assert _run(out, "--stage", "pack").returncode == 0
        r = _run(out, "--stage", "profile", "--dialect", "oracle", "--scope", "data_date = '2026-12-18'")
        assert r.returncode == 0, r.stderr
        sql = _read(_sem(out) / "profile.sql")
        assert "FETCH FIRST 10 ROWS ONLY" in sql and "LIMIT" not in sql
        assert sql.count("WHERE data_date = '2026-12-18'") == 29

    def test_data_round_trip_to_verified_manual(self, out, con):
        assert _run(out).returncode == 0
        sem = _sem(out)
        _execute_written_script(con, sem, "profile")
        r = _run(out, "--stage", "merge")
        assert r.returncode == 0, r.stderr
        assert "行数 400；" in r.stdout and "剖析 齐 / 粒度 齐" in r.stdout

        r = _run(out, "--stage", "targeted")
        assert r.returncode == 0 and (sem / "targeted.sql").exists(), r.stderr
        assert _norm_sql(_read(sem / "targeted.sql")) == _norm_sql(_read(EXPECTED / "targeted.sql"))
        _execute_written_script(con, sem, "targeted")
        r = _run(out, "--stage", "merge", "--results", str(sem / "targeted_results.json"))
        assert r.returncode == 0, r.stderr
        assert _read(sem / "verification_report.md") == _read(EXPECTED / "verification_report.md")

        pack = load_pack(sem / "pack.json")
        assert pack["data_evidence"]["rows"] == 400
        assert sv.mandatory_status(pack)["verified"] is True
        _write_card(out, reference_card(pack, with_data=True))
        r = _run(out, "--stage", "validate")
        assert r.returncode == 0 and "状态: verified" in r.stdout, r.stdout
        r = _run(out, "--stage", "render", "--round", "2")
        assert r.returncode == 0 and "状态 verified" in r.stdout, r.stderr
        expected = _read(EXPECTED / "asset_manual.verified.md").replace("第 1 轮", "第 2 轮")
        assert _norm_md(_read(_manual(out))) == _norm_md(expected)

    def test_regenerating_script_keeps_transcribed_results(self, out, con):
        assert _run(out).returncode == 0
        sem = _sem(out)
        _execute_written_script(con, sem, "profile")
        before = _read(sem / "profile_results.json")
        assert _run(out, "--stage", "profile").returncode == 0
        assert _read(sem / "profile_results.json") == before

    def test_merge_without_results_is_arg_error(self, out):
        assert _run(out, "--stage", "pack").returncode == 0
        r = _run(out, "--stage", "merge")
        assert r.returncode == 2 and "找不到结果文件" in r.stderr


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

    def test_card_claiming_data_without_data_is_rejected(self, out_all):
        out, _ = out_all
        card = reference_card(load_pack(_sem(out) / "pack.json"))
        card["row_type"]["confirmation"] = "data"            # 没查过数据就说数据坐实
        _write_card(out, card)
        r = _run(out, "--stage", "validate")
        assert r.returncode == 1 and "[等级不可升] row_type" in r.stdout

    def test_custom_card_path(self, out_all, tmp_path):
        out, _ = out_all
        card_path = tmp_path / "my_card.json"
        card_path.write_text(json.dumps(reference_card(load_pack(_sem(out) / "pack.json")),
                                        ensure_ascii=False), encoding="utf-8")
        r = _run(out, "--stage", "validate", "--card", str(card_path))
        assert r.returncode == 0 and "形式校验通过" in r.stdout
