"""端到端的「模型调查」模拟 + 黄金快照生成。

    python3 tests/fixtures/ontology/_golden.py

模拟的是真实分工：
    /analyze（引擎）落下知识草稿 → 本体技能读草稿出概要（ontology_view）→
    模型写说明书（_reference_manual）→ 跑可选的基础画像并记账 →
    模型按自己的疑问写 SQL 去查并逐笔记账（_sqlite_sim.MODEL_CHECKS）→ 工具判主张 →
    模型修订说明书 → 渲染

产出（expected/ 之下，时间戳已归一化）：
    summary.md / profile.sql           本体技能的准备产物
    asset_manual.static.md             静态版渲染的说明书（草稿）
    verification_report.md             数据检查报告
    asset_manual.verified.md           数据检查后的版本渲染的说明书（已验证）

测试里拿模块函数和两个技能 CLI 的实际产出与这些文件逐行比对。
"""

import contextlib
import io
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
ANALYZER_REF = ROOT / "dws-pipeline-analyzer" / "references"
sys.path.insert(0, str(ANALYZER_REF))
sys.path.insert(0, str(ROOT / "dws-asset-ontology" / "references"))
sys.path.insert(0, str(HERE))

from pipeline_core import run_from_dir  # noqa: E402

import ontology_checks as ovc  # noqa: E402
import ontology_manual as om  # noqa: E402
import ontology_view as ov  # noqa: E402
from _reference_manual import reference_manual  # noqa: E402
from _sqlite_sim import MODEL_CHECKS, make_db, run_sql, run_sql_text  # noqa: E402

ASSET_DIRNAME = "DWB_CUST_ASSET_D"


def make_asset_dir(root=None) -> Path:
    """造一个「/analyze 刚跑完」的资产目录：引擎落知识草稿到 _internal/，返回资产目录。"""
    root = Path(root or tempfile.mkdtemp(prefix="ont_asset_"))
    asset_dir = root / ASSET_DIRNAME
    internal = asset_dir / "_internal"
    internal.mkdir(parents=True, exist_ok=True)
    with contextlib.redirect_stdout(io.StringIO()):
        knowledge = run_from_dir(str(HERE / ASSET_DIRNAME), include_dq=True, channel="evidence")["knowledge"]
    knowledge.get("meta", {}).pop("_timings", None)       # 与 analyze 落盘时一致
    knowledge["meta"]["analysis_time"] = "2026-01-01 00:00:00"
    (internal / "knowledge_draft.json").write_text(
        json_dumps(knowledge), encoding="utf-8")
    return asset_dir


def json_dumps(obj) -> str:
    import json
    return json.dumps(obj, ensure_ascii=False, indent=2)


def build_dossier(asset_dir: Path) -> dict:
    """像本体技能的 prepare 一样读草稿（挂上已有的数据证据）。"""
    return ov.load_dossier(asset_dir)


def log_all_checks(dossier: dict, con) -> list:
    """像模型一样把做过的检查逐笔记账，返回记录条目列表（数据证据随之回填）。

    先记账可选的基础画像（S001 记 row_count，其余 7 条并成一笔 profile），再记模型自己决定的检查。
    """
    work = Path(tempfile.mkdtemp(prefix="ont_log_"))
    script = ovc.build_profile_script(dossier)
    sql_path = work / "profile.sql"
    sql_path.write_text(ovc.render_script_sql(script), encoding="utf-8")
    tables = run_sql_text(con, sql_path.read_text(encoding="utf-8"))
    entries = [ovc.make_check(dossier, "row_count", [], "范围内的总行数（基础画像脚本 S001）",
                              script["statements"][0]["sql"], [tables["S001"]])]
    entries.append(ovc.make_check(
        dossier, "profile", [], "全列基础画像（基础画像脚本 S002 起，共 7 条）",
        "（见 profile.sql）", [tables[k] for k in sorted(tables) if k != "S001"]))
    for c in MODEL_CHECKS:
        entries.append(ovc.make_check(dossier, c["check"], c["fields"], c["purpose"], c["sql"],
                                      [run_sql(con, c["sql"])]))
    ovc.judge_checks(dossier, entries)
    return entries


def _norm_time(md: str) -> str:
    return re.sub(r"生成时间 \d{4}-\d\d-\d\d \d\d:\d\d", "生成时间 <T>", md)


def _norm_sql(sql: str) -> str:
    return re.sub(r"生成时间：[\d-]+ [\d:]+", "生成时间：<T>", sql)


def main() -> None:
    expected = HERE / "expected"
    expected.mkdir(exist_ok=True)
    for old in expected.glob("*"):
        old.unlink()
    dossier = build_dossier(make_asset_dir())
    (expected / "summary.md").write_text(ov.render_dossier(dossier), encoding="utf-8")
    (expected / "profile.sql").write_text(
        _norm_sql(ovc.render_script_sql(ovc.build_profile_script(dossier))), encoding="utf-8")

    static = reference_manual(dossier)
    errors = om.validate_manual(static, dossier)
    assert not errors, errors
    assert om.manual_status(static, dossier)["status"] == "draft"
    (expected / "asset_manual.static.md").write_text(
        _norm_time(om.render_manual(static, dossier)), encoding="utf-8")

    con = make_db()
    log_all_checks(dossier, con)
    assert ovc.mandatory_status(dossier, static["row"]["grain_fields"])["verified"]
    (expected / "verification_report.md").write_text(
        ovc.render_verification_report(dossier, static["row"]["grain_fields"]), encoding="utf-8")

    verified = reference_manual(dossier, with_data=True)
    errors = om.validate_manual(verified, dossier)
    assert not errors, errors
    assert om.manual_status(verified, dossier)["status"] == "verified"
    (expected / "asset_manual.verified.md").write_text(
        _norm_time(om.render_manual(verified, dossier)), encoding="utf-8")
    print(f"黄金快照已更新: {expected}")


if __name__ == "__main__":
    main()
