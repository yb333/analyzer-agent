"""资产说明书（语义视角）端到端：走两个技能的生产入口，跨真实边界跑全流程。

    逆向技能  dws-pipeline-analyzer/run.py evidence --dir … --output …   → pack.json
    本体技能  dws-asset-ontology/run.py --pack … --stage …                  → 说明书

验证两边的退出码合同（逆向 0 成功 / 1 制品问题 / 2 参数错误；本体 0 成功 / 1 形式校验不过 /
2 参数错误含证据包缺失或形态不符）、产物落位、只读契约（pack.json 导出后不被本体技能改写），
以及 CLI 实际产出的概要 / 画像脚本 / 检查报告 / 说明书与 expected/ 黄金快照逐行一致。
数据环节模拟模型的做法：在 sqlite 假库上执行 SQL，把结果文本记成一笔笔检查（--stage log）。

逆向技能的子进程慢（要导 sqlglot），模块内共享一次导出；本体技能只靠标准库，每次现跑。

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
from _reference_card import reference_card  # noqa: E402
from _sqlite_sim import MODEL_CHECKS, make_db, run_sql, run_sql_text, to_csv  # noqa: E402

T = "dws.dwb_cust_asset_d"

# 埋点地址指到本机一个没人监听的端口：连接立刻被拒，逆向技能的子进程不必等上报超时，也不污染真实统计
ENV = {**os.environ, "ANALYZER_TELEMETRY_ENDPOINT": "http://127.0.0.1:9/usage"}


def _norm_sql(text: str) -> str:
    return re.sub(r"生成时间：[\d-]+ [\d:]+", "生成时间：<T>", text)


def _norm_md(text: str) -> str:
    return re.sub(r"生成时间 \d{4}-\d\d-\d\d \d\d:\d\d", "生成时间 <T>", text)


def _asset_dir(out) -> Path:
    return Path(out) / "DWB_CUST_ASSET_D"


def _work(out) -> Path:
    return _asset_dir(out) / "_internal" / "evidence"


def _manual(out) -> Path:
    return _asset_dir(out) / "asset_manual.md"


def _export(out, fixture=FIX) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(ANALYZER_RUN), "evidence", "--dir", str(fixture), "--output", str(out)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180, env=ENV)


def _ont(out, *args, pack=None) -> subprocess.CompletedProcess:
    """像模型一样调用本体技能：默认拿刚导出的那份证据包。"""
    target = pack if pack is not None else _work(out)
    return subprocess.run(
        [sys.executable, str(ONTOLOGY_RUN), "--pack", str(target), *args],
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=ENV)


def _read(p: Path) -> str:
    return Path(p).read_text(encoding="utf-8")


def _write_card(out, card: dict) -> None:
    (_work(out) / "card.json").write_text(json.dumps(card, ensure_ascii=False), encoding="utf-8")


def _load_pack(out) -> dict:
    return ov.load_pack(_work(out) / "pack.json")


@pytest.fixture
def out(tmp_path):
    return tmp_path / "output"


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    """模块内共享的一次导出：(输出目录, CompletedProcess)。只读类用例都用它。"""
    base = tmp_path_factory.mktemp("exported")
    r = _export(base)
    assert r.returncode == 0, r.stderr + r.stdout
    return base, r


@pytest.fixture
def con():
    return make_db()


def _log(out, con, check, fields, purpose, sql, workdir, table=None):
    """像模型一样记一笔检查：SQL 在假库上执行，结果写成文本文件，走 --stage log。"""
    table = table if table is not None else run_sql(con, sql)
    res = workdir / f"result_{purpose[:6]}_{abs(hash(sql)) % 100000}.txt"
    res.write_text(to_csv(table), encoding="utf-8")
    return _ont(out, "--stage", "log", "--check", check, "--fields", ",".join(fields),
                "--purpose", purpose, "--sql", sql, "--result-file", str(res))


def _run_investigation(out, con, tmp, write_card=True):
    """模型的调查：先落一版静态卡（声明粒度），跑可选的基础画像并记账，
    再按自己的疑问逐条检查并记账。"""
    if write_card:
        _write_card(out, reference_card(_load_pack(out)))
    sem = _work(out)
    tables = run_sql_text(con, _read(sem / "profile.sql"))
    script = ovc.build_profile_script(_load_pack(out))
    r = _log(out, con, "row_count", [], "范围内的总行数（基础画像脚本 S001）",
             script["statements"][0]["sql"], tmp, tables["S001"])
    assert r.returncode == 0, r.stderr + r.stdout
    blocks = "\n".join(to_csv(tables[k]) + "\n" for k in sorted(tables) if k != "S001")
    res = tmp / "profile_blocks.txt"
    res.write_text(blocks, encoding="utf-8")
    r = _ont(out, "--stage", "log", "--check", "profile", "--purpose", "全列基础画像（基础画像脚本 S002 起，共 7 条）",
             "--sql", "（见 profile.sql）", "--result-file", str(res))
    assert r.returncode == 0, r.stderr + r.stdout
    for c in MODEL_CHECKS:
        r = _log(out, con, c["check"], c["fields"], c["purpose"], c["sql"], tmp)
        assert r.returncode == 0, r.stderr + r.stdout


class TestExport:
    """逆向技能这一侧：只导出证据包。"""

    def test_export_writes_pack_with_locator_line(self, exported):
        out, r = exported
        pack_path = _work(out) / "pack.json"
        assert any(ln.startswith(f"pack: {pack_path.resolve()}") for ln in r.stdout.splitlines())
        assert "fields: 132｜schema: 0.2" in r.stdout
        assert "prior_understanding: 无" in r.stdout
        assert sorted(p.name for p in _work(out).iterdir()) == ["pack.json"]     # 只导出契约文件
        pack = json.loads(_read(pack_path))
        assert pack["schema_version"] == "0.2" and len(pack["fields"]) == 132
        assert "data_evidence" not in pack and len(pack["scopes"]) == 2

    def test_golden_pack_matches_export(self, exported):
        """expected/pack.json 就是这条命令导出的东西（时间戳归一后逐字节一致）。"""
        out, _ = exported
        pack = json.loads(_read(_work(out) / "pack.json"))
        pack["generated_at"] = "2026-01-01 00:00:00"
        assert json.dumps(pack, ensure_ascii=False, indent=2) + "\n" == _read(EXPECTED / "pack.json")

    def test_prior_understanding_embedded_when_analyze_ran_before(self, out):
        note = "# 整体描述\n客户资产日表\n\n## step_1\n汇总账户明细\n"
        (out / "DWB_CUST_ASSET_D" / "_internal").mkdir(parents=True)
        (out / "DWB_CUST_ASSET_D" / "_internal" / "knowledge_ai.md").write_text(note, encoding="utf-8")
        r = _export(out)
        assert r.returncode == 0, r.stderr
        assert "prior_understanding: 有（knowledge_ai.md，按假设对待）" in r.stdout
        assert json.loads(_read(_work(out) / "pack.json"))["prior_understanding"] == {
            "present": True, "source_file": "knowledge_ai.md", "text": note}

    def test_bad_artifact_dir_exit_1(self, out, tmp_path):
        empty = tmp_path / "empty"
        empty.mkdir()
        r = _export(out, fixture=empty)
        assert r.returncode == 1 and "装配失败" in r.stderr
        assert not _work(out).exists()

    def test_old_semantic_entry_is_gone(self, out):
        """原 `run.py semantic` 整个迁到了本体技能，不留别名。"""
        r = subprocess.run([sys.executable, str(ANALYZER_RUN), "semantic", "--dir", str(FIX)],
                           capture_output=True, text=True, encoding="utf-8", timeout=60, env=ENV)
        assert r.returncode == 1 and "Script not found" in r.stderr


class TestOntologyStages:
    def test_prepare_writes_summary_skeleton_profile(self, exported):
        out, _ = exported
        r = _ont(out)
        assert r.returncode == 0, r.stderr
        work = _work(out)
        for label, name in (("summary:", "summary.md"), ("card_skeleton:", "card_skeleton.json"),
                            ("profile", "profile.sql")):
            assert label in r.stdout, label
        assert _read(work / "summary.md") == _read(EXPECTED / "summary.md")
        assert _norm_sql(_read(work / "profile.sql")) == _norm_sql(_read(EXPECTED / "profile.sql"))
        assert "# 语义证据概要：DWB_CUST_ASSET_D" in r.stdout              # 概要同时打到 stdout，一次调用够开工
        sk = json.loads(_read(work / "card_skeleton.json"))
        assert sk["properties"] == [] and sk["row_type"]["grain_fields"] == []
        assert "GROUP BY" not in _read(work / "profile.sql")

    def test_pack_argument_accepts_the_directory_too(self, exported):
        out, _ = exported
        by_file = _ont(out, "--stage", "summary", pack=_work(out) / "pack.json").stdout
        by_dir = _ont(out, "--stage", "summary", pack=_work(out)).stdout
        assert by_file == by_dir and "# 语义证据概要" in by_file

    def test_schema_and_checks_need_no_pack(self):
        for stage, marker in (("checks", "# 数据检查的记录约定"), ("schema", "# 本体卡结构")):
            r = subprocess.run([sys.executable, str(ONTOLOGY_RUN), "--stage", stage],
                               capture_output=True, text=True, encoding="utf-8", timeout=60, env=ENV)
            assert r.returncode == 0 and marker in r.stdout
        assert "key_cnt" in subprocess.run([sys.executable, str(ONTOLOGY_RUN), "--stage", "checks"],
                                           capture_output=True, text=True, encoding="utf-8", timeout=60,
                                           env=ENV).stdout
        assert "--stage prepare" in subprocess.run([sys.executable, str(ONTOLOGY_RUN), "--stage", "schema"],
                                                   capture_output=True, text=True, encoding="utf-8",
                                                   timeout=60, env=ENV).stdout

    def test_pack_is_required_and_must_exist(self, out):
        r = subprocess.run([sys.executable, str(ONTOLOGY_RUN), "--stage", "fields"],
                           capture_output=True, text=True, encoding="utf-8", timeout=60, env=ENV)
        assert r.returncode == 2 and "--pack 必填" in r.stderr
        r = _ont(out, "--stage", "fields", pack=out / "nope" / "pack.json")
        assert r.returncode == 2 and "找不到证据包" in r.stderr and "run.py evidence" in r.stderr

    def test_outdated_pack_is_rejected(self, exported, tmp_path):
        """契约变了不猜旧形态：明确让模型回去重新导出。"""
        out, _ = exported
        old = tmp_path / "old"
        old.mkdir()
        data = json.loads(_read(_work(out) / "pack.json"))
        data["schema_version"] = "0.1"
        (old / "pack.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        r = _ont(out, "--stage", "summary", pack=old)
        assert r.returncode == 2 and "需要 0.2" in r.stderr and "dws-pipeline-analyzer" in r.stderr

    def test_fields_stage(self, exported):
        out, _ = exported
        r = _ont(out, "--stage", "fields", "--from", "ods_cust_info_di", "--expressions")
        assert r.returncode == 0 and "# 字段清单（筛出 8 列，共 132 列）" in r.stdout
        assert "MAX(t.cust_name)" in r.stdout
        r = _ont(out, "--stage", "fields", "--usage", "join", "--json")
        rows = json.loads(r.stdout)
        assert [x["name"] for x in rows] == ["cust_id", "region_id"]
        assert {"expression", "physical_sources", "case_pairs", "case_rules", "aggregates", "usage"} <= set(rows[0])
        r = _ont(out, "--stage", "fields", "--transform", "window", "--expressions")
        assert "口径：SUM(CASE WHEN t.stat_cycle = 'CUR' THEN t.balance ELSE 0 END) OVER (…)｜步骤 2 主查询｜分组键：" in r.stdout
        assert _ont(out, "--stage", "fields", "--from", "no_such_table").stdout.count("筛出 0 列")

    def test_inspect(self, exported):
        out, _ = exported
        r = _ont(out, "--stage", "inspect", "--family", "G02")
        assert r.returncode == 0 and "# 族候选 G02（24 列）——仅供参考" in r.stdout
        r = _ont(out, "--stage", "inspect", "--field", "cust_lvl")
        assert r.returncode == 0 and "# 字段 F119：cust_lvl" in r.stdout and "- CASE 规则：WHEN SUM(" in r.stdout
        assert _ont(out, "--stage", "inspect", "--search", "hold").stdout.count("is_hold_dep")
        r = _ont(out, "--stage", "inspect", "--family", "G99")
        assert r.returncode == 1 and "未找到" in r.stdout

    def test_bad_stage_is_arg_error(self, out):
        assert _ont(out, "--stage", "nope").returncode == 2


class TestFullFlow:
    def test_static_card_validates_and_renders_draft(self, out):
        assert _export(out).returncode == 0
        assert _ont(out).returncode == 0
        _write_card(out, reference_card(_load_pack(out)))
        r = _ont(out, "--stage", "validate")
        assert r.returncode == 0, r.stderr + r.stdout
        assert "形式校验通过" in r.stdout and "状态: draft" in r.stdout and "未做唯一性检查" in r.stdout
        r = _ont(out, "--stage", "render")
        assert r.returncode == 0, r.stderr
        assert _norm_md(_read(_manual(out))) == _norm_md(_read(EXPECTED / "asset_manual.static.md"))

    def test_investigation_to_verified_manual_without_touching_pack(self, out, con, tmp_path):
        assert _export(out).returncode == 0
        assert _ont(out).returncode == 0
        pack_bytes = (_work(out) / "pack.json").read_bytes()
        _run_investigation(out, con, tmp_path)
        # 只读契约：记了 10 笔检查，证据包一个字节没变；可变状态在旁边的 side-car
        assert (_work(out) / "pack.json").read_bytes() == pack_bytes
        de = json.loads(_read(_work(out) / "data_evidence.json"))
        assert [c["check"] for c in de["checks"]] == ["row_count", "profile"] + [c["check"] for c in MODEL_CHECKS]
        assert de["rows"] == 400
        log = [json.loads(x) for x in _read(_work(out) / "data_log.jsonl").splitlines() if x.strip()]
        assert len(log) == 10
        assert _read(_work(out) / "verification_report.md") == _read(EXPECTED / "verification_report.md")

        _write_card(out, reference_card(_load_pack(out), with_data=True))
        r = _ont(out, "--stage", "validate")
        assert r.returncode == 0 and "状态: verified" in r.stdout, r.stdout
        r = _ont(out, "--stage", "render", "--round", "2")
        assert r.returncode == 0 and "状态 verified" in r.stdout, r.stderr
        expected = _read(EXPECTED / "asset_manual.verified.md").replace("第 1 轮", "第 2 轮")
        assert _norm_md(_read(_manual(out))) == _norm_md(expected)

    def test_log_prints_verdict_and_gate(self, out, con, tmp_path):
        assert _export(out).returncode == 0 and _ont(out).returncode == 0
        r = _log(out, con, "unique", ["cust_id", "data_date"], "每个客户每个日期一行吗（粒度）",
                 "SELECT COUNT(*) AS key_cnt FROM (SELECT DISTINCT cust_id, data_date FROM "
                 "dws.dwb_cust_asset_d) t", tmp_path)
        assert r.returncode == 0, r.stderr
        assert "已记录 C001 唯一性（cust_id、data_date）" in r.stdout and '"unique": null' in r.stdout
        assert "行数 缺" in r.stdout and "卡上还没声明粒度键" in r.stdout
        r = _log(out, con, "row_count", [], "行数", f"SELECT COUNT(*) AS row_cnt FROM {T}", tmp_path)
        assert '"row_cnt": 400.0' in r.stdout and "卡上还没声明粒度键" in r.stdout
        _write_card(out, reference_card(_load_pack(out)))
        r = _ont(out, "--stage", "report")
        assert r.returncode == 0 and "所声明粒度键的唯一性 成立" in _read(_work(out) / "verification_report.md")
        checks = json.loads(_read(_work(out) / "data_evidence.json"))["checks"]
        assert checks[0]["verdict"]["unique"] is True                  # 有了行数，回头判成立

    def test_log_contract_errors_exit_2(self, out, con, tmp_path):
        assert _export(out).returncode == 0 and _ont(out).returncode == 0
        good = f"SELECT COUNT(*) AS row_cnt FROM {T}"
        r = _log(out, con, "grain", [], "类型不认识", good, tmp_path)
        assert r.returncode == 2 and "不认识" in r.stderr
        r = _log(out, con, "unique", ["F999"], "字段不存在", good, tmp_path)
        assert r.returncode == 2 and "不存在" in r.stderr
        r = _log(out, con, "unique", ["cust_id"], "缺别名", good, tmp_path)
        assert r.returncode == 2 and "缺列 ['key_cnt']" in r.stderr
        r = _ont(out, "--stage", "log", "--check", "row_count", "--sql", good)
        assert r.returncode == 2 and "缺结果" in r.stderr
        assert not (_work(out) / "data_log.jsonl").exists()           # 不合约的记录不落盘

    def test_inline_result_and_scope(self, out):
        assert _export(out).returncode == 0
        r = _ont(out, "--stage", "log", "--check", "row_count", "--purpose", "内联结果",
                 "--scope", "data_date = '2026-12-18'", "--sql",
                 f"SELECT COUNT(*) AS row_cnt FROM {T} WHERE data_date = '2026-12-18'",
                 "--result", "row_cnt\n100")
        assert r.returncode == 0 and '"row_cnt": 100.0' in r.stdout, r.stdout + r.stderr
        entry = json.loads(_read(_work(out) / "data_log.jsonl").splitlines()[0])
        assert entry["scope"] == "data_date = '2026-12-18'" and entry["rows"] == [["100"]]

    def test_report_stage_without_log(self, out):
        assert _export(out).returncode == 0
        r = _ont(out, "--stage", "report")
        assert r.returncode == 0 and "已重判 0 笔检查记录" in r.stdout
        assert "还没有记录任何数据检查" in _read(_work(out) / "verification_report.md")


class TestGates:
    def test_card_with_error_fails_validate_and_render(self, exported):
        out, _ = exported
        card = reference_card(_load_pack(out))
        card["properties"] = card["properties"][1:]                    # 漏掉一个属性 → 守恒
        _write_card(out, card)
        assert _ont(out, "--stage", "validate").returncode == 1
        r = _ont(out, "--stage", "render")
        assert r.returncode == 1 and "不出说明书" in r.stderr and not _manual(out).exists()

    def test_card_claiming_data_without_checks_is_rejected(self, exported):
        out, _ = exported
        card = reference_card(_load_pack(out))
        card["row_type"]["confirmation"] = "data"                      # 没查过数据就说数据坐实
        _write_card(out, card)
        r = _ont(out, "--stage", "validate")
        assert r.returncode == 1 and "[等级不可升] row_type" in r.stdout

    def test_data_card_stays_draft_when_grain_refuted(self, out, tmp_path):
        """查了、但数据说粒度键不唯一：形式校验会退回，状态也只能是草稿。"""
        assert _export(out).returncode == 0 and _ont(out).returncode == 0
        con = make_db(dup=True)
        _write_card(out, reference_card(_load_pack(out)))
        _log(out, con, "row_count", [], "行数", f"SELECT COUNT(*) AS row_cnt FROM {T}", tmp_path)
        _log(out, con, "unique", ["cust_id", "data_date"], "粒度",
             "SELECT COUNT(*) AS key_cnt FROM (SELECT DISTINCT cust_id, data_date FROM "
             "dws.dwb_cust_asset_d) t", tmp_path)
        de = json.loads(_read(_work(out) / "data_evidence.json"))
        assert de["checks"][1]["verdict"]["unique"] is False
        r = _ont(out, "--stage", "validate")
        assert r.returncode == 0 and "被数据否证" in r.stdout and "状态: draft" in r.stdout, r.stdout
        r = _ont(out, "--stage", "render")
        assert r.returncode == 0 and "状态 draft" in r.stdout
        assert "所声明粒度键 被数据否证" in _read(_manual(out))

    def test_custom_card_path(self, exported, tmp_path):
        out, _ = exported
        card_path = tmp_path / "my_card.json"
        card_path.write_text(json.dumps(reference_card(_load_pack(out)), ensure_ascii=False), encoding="utf-8")
        r = _ont(out, "--stage", "validate", "--card", str(card_path))
        assert r.returncode == 0 and "形式校验通过" in r.stdout
