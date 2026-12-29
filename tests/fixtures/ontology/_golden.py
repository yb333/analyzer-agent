"""端到端的「模型调查」模拟 + 黄金快照生成。

    python3 tests/fixtures/ontology/_golden.py

模拟的是真实分工：
    /analyze（引擎）落下知识草稿 → 本体技能读草稿出概要（ontology_view）→
    模型写说明书（_reference_manual）→ 跑基础画像并记账 →
    模型按自己的疑问写 SQL 和主张去查并逐笔记账（_sqlite_sim.MODEL_CHECKS）→ 工具算真假 →
    模型修订说明书 → 渲染

产出（expected/ 之下，时间戳已归一化）：
    schema.md                           说明书的结构说明 + 怎么记检查（打给模型看的文档）
    summary.md / profile.sql           本体技能的准备产物
    asset_manual.static.md             静态版渲染的说明书（草稿）
    verification_report.md             数据检查报告
    profile_report.md                   画像报告（事实 / 意外 / 留给你的问题）
    asset_manual.verified.md           数据检查后的版本渲染的说明书（已验证）

测试里拿模块函数和两个技能 CLI 的实际产出与这些文件逐行比对。
"""

import contextlib
import io
import json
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
from _sqlite_sim import MODEL_CHECKS, make_db, run_sql, run_sql_text, to_json  # noqa: E402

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
        json.dumps(knowledge, ensure_ascii=False, indent=2), encoding="utf-8")
    return asset_dir


def build_dossier(asset_dir: Path) -> dict:
    """像本体技能的 prepare 一样读草稿（挂上已有的数据证据）。"""
    return ov.load_dossier(asset_dir)


def run_profile(dossier: dict, con, max_rounds: int = 6, manual: dict = None, asks: list = None) -> list:
    """像模型一样跑画像：逐条执行画像脚本里的语句，结果经 dbkit 式 JSON 再解析（和内网走的路一样），按语句编号记下。

    记下后工具可能按事实又出下一批语句：循环到没有新语句为止；然后把模型读到报告后问的（asks，第二档）也跑掉。返回全部记录条目；
    数据证据随之回填（dossier["profile_script"] 挂上当前脚本）。
    """
    entries, seen = [], set()

    def drain():
        for _ in range(max_rounds):
            script = ovc.build_profile_script(dossier, manual=manual)
            dossier["profile_script"] = script
            fresh = [s for s in script["statements"] if s["id"] not in seen]
            if not fresh:
                return
            for s in fresh:
                seen.add(s["id"])
                text = to_json(run_sql(con, s["sql"]))          # dbkit 的 JSON 原样存盘
                entries.append(ovc.make_statement_result(s["id"], ovc.parse_result_text(text), s["fingerprint"]))
            ovc.judge(dossier, entries)
        raise AssertionError("画像语句一直出不完")

    drain()
    if asks:                                                   # 读报告时问到的问题：--stage ask --null-of cert_no
        dossier["asks"] = [ovc.normalize_ask(dossier, k, [x]) for k, x in asks]
        drain()
    return entries


def log_all_checks(dossier: dict, con, manual: dict = None) -> list:
    """像模型一样：写好说明书（默认用参考说明书的静态版，粒度键已声明）→ 跑画像并记账（工具按声明起草的粒度键标准检查
    也在里面）→ 把自己的检查逐笔记账；返回记录条目列表（数据证据随之回填）。"""
    entries = run_profile(dossier, con, manual=manual if manual is not None else reference_manual(dossier),
                          asks=[("null_of", "cert_no")])      # 报告问"cert_no 的空值率 50%，跟着谁走？"——模型问了一句
    for c in MODEL_CHECKS:
        entries.append(ovc.make_check(dossier, c["purpose"], c["sql"], [run_sql(con, c["sql"])],
                                      fields=c["fields"], kind=c["kind"], claim=c["claim"]))
    ovc.judge(dossier, entries)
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
    (expected / "schema.md").write_text(om.manual_schema_doc(), encoding="utf-8")

    static = reference_manual(dossier)
    result = om.check_manual(static, dossier)
    assert not result["gaps"] and not result["reminders"], result
    assert result["status"] == "draft"                      # 没查数据：停在草稿
    (expected / "asset_manual.static.md").write_text(
        _norm_time(om.render_manual(static, dossier)), encoding="utf-8")

    con = make_db()
    log_all_checks(dossier, con)
    grain = static["row"]["grain_fields"]
    assert ovc.grain_status(dossier, grain)["holds"] is True
    (expected / "profile_report.md").write_text(ovc.render_profile_report(dossier, static), encoding="utf-8")
    (expected / "verification_report.md").write_text(
        ovc.render_verification_report(dossier, grain), encoding="utf-8")

    verified = reference_manual(dossier, with_data=True)
    result = om.check_manual(verified, dossier)
    assert not result["gaps"] and not result["reminders"], result
    assert result["status"] == "verified"
    (expected / "asset_manual.verified.md").write_text(
        _norm_time(om.render_manual(verified, dossier)), encoding="utf-8")
    print(f"黄金快照已更新: {expected}")


if __name__ == "__main__":
    main()
