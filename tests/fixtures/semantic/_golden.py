"""端到端的「模型调查」模拟 + 黄金快照生成。

    python3 tests/fixtures/semantic/_golden.py

模拟的是模型主导的流程：
    工具取证（pack）→ 模型读证据、自己判断、写静态卡 → 跑可选的基础画像并记账 →
    模型按自己的疑问写 SQL 去查并逐笔记账（_sqlite_sim.MODEL_CHECKS）→ 工具判主张 →
    模型修订卡 → 渲染

产出（expected/ 之下，时间戳行已归一化）：
    summary.md / profile.sql           取证产物
    asset_manual.static.md             静态卡渲染的说明书（草稿）
    verification_report.md             数据检查报告
    asset_manual.verified.md           修订后的卡渲染的说明书（已验证）

测试里拿模块函数和 CLI 的实际产出与这些文件逐行比对。
"""

import contextlib
import io
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
sys.path.insert(0, str(ROOT / "dws-pipeline-analyzer" / "references"))
sys.path.insert(0, str(HERE))

from pipeline_core import run_from_dir  # noqa: E402

import semantic_card as sc  # noqa: E402
import semantic_evidence as ev  # noqa: E402
import semantic_verify as sv  # noqa: E402
from _reference_card import reference_card  # noqa: E402
from _sqlite_sim import MODEL_CHECKS, make_db, run_sql, run_sql_text  # noqa: E402


def build_pack() -> dict:
    with contextlib.redirect_stdout(io.StringIO()):
        core = run_from_dir(str(HERE / "dwb_cust_asset_d"), include_dq=True, channel="semantic")
    return ev.build_pack(core)


def log_all_checks(pack: dict, con) -> list:
    """像模型一样把做过的检查逐笔记账，返回记录条目列表（pack 的数据证据随之回填）。

    先记账可选的基础画像（S001 记 row_count，其余 7 条并成一笔 profile），再记模型自己决定的检查。
    """
    script = sv.build_profile_script(pack)
    tables = run_sql_text(con, sv.render_script_sql(script))
    entries = [sv.make_check(pack, "row_count", [], "范围内的总行数（基础画像脚本 S001）",
                             script["statements"][0]["sql"], [tables["S001"]])]
    entries.append(sv.make_check(
        pack, "profile", [], "全列基础画像（基础画像脚本 S002 起，共 7 条）",
        "（见 profile.sql）", [tables[k] for k in sorted(tables) if k != "S001"]))
    for c in MODEL_CHECKS:
        entries.append(sv.make_check(pack, c["check"], c["fields"], c["purpose"], c["sql"],
                                     [run_sql(con, c["sql"])]))
    sv.judge_checks(pack, entries)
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
    pack = build_pack()
    (expected / "summary.md").write_text(ev.render_summary(pack), encoding="utf-8")
    (expected / "profile.sql").write_text(
        _norm_sql(sv.render_script_sql(sv.build_profile_script(pack))), encoding="utf-8")

    static_card = reference_card(pack)
    errors = sc.validate_card(static_card, pack)
    assert not errors, errors
    assert sc.card_status(static_card, pack)["status"] == "draft"
    (expected / "asset_manual.static.md").write_text(
        _norm_time(sc.render_manual(static_card, pack)), encoding="utf-8")

    con = make_db()
    log_all_checks(pack, con)
    assert sv.mandatory_status(pack, static_card["row_type"]["grain_fields"])["verified"]
    (expected / "verification_report.md").write_text(
        sv.render_verification_report(pack, static_card["row_type"]["grain_fields"]), encoding="utf-8")

    card = reference_card(pack, with_data=True)
    errors = sc.validate_card(card, pack)
    assert not errors, errors
    assert sc.card_status(card, pack)["status"] == "verified"
    (expected / "asset_manual.verified.md").write_text(
        _norm_time(sc.render_manual(card, pack)), encoding="utf-8")
    print(f"黄金快照已更新: {expected}")


if __name__ == "__main__":
    main()
