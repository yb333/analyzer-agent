"""端到端的「模型调查」模拟 + 黄金快照生成。

    python3 tests/fixtures/ontology/_golden.py

模拟的是两个技能的真实分工：
    逆向技能导出证据包（evidence_pack.build_pack）→
    本体技能读包出概要（ontology_view）→ 模型读证据、自己判断、写静态卡 →
    跑可选的基础画像并记账 → 模型按自己的疑问写 SQL 去查并逐笔记账（_sqlite_sim.MODEL_CHECKS）→
    工具判主张 → 模型修订卡 → 渲染

产出（expected/ 之下，时间戳已归一化）：
    pack.json                         证据包本身——契约快照：引擎或建包逻辑一变，这里就能看到契约怎么变
    summary.md / profile.sql           本体技能的准备产物
    asset_manual.static.md             静态卡渲染的说明书（草稿）
    verification_report.md             数据检查报告
    asset_manual.verified.md           修订后的卡渲染的说明书（已验证）

测试里拿模块函数和两个技能 CLI 的实际产出与这些文件逐行比对。
"""

import contextlib
import io
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent.parent
sys.path.insert(0, str(ROOT / "dws-pipeline-analyzer" / "references"))
sys.path.insert(0, str(ROOT / "dws-asset-ontology" / "references"))
sys.path.insert(0, str(HERE))

from pipeline_core import run_from_dir  # noqa: E402

import evidence_pack as ep  # noqa: E402
import ontology_card as oc  # noqa: E402
import ontology_checks as ovc  # noqa: E402
import ontology_view as ov  # noqa: E402
from _reference_card import reference_card  # noqa: E402
from _sqlite_sim import MODEL_CHECKS, make_db, run_sql, run_sql_text  # noqa: E402


def core_of_fixture():
    """走逆向技能的装配核拿到 fixture 的 core（与 `run.py evidence` 同一条链）。"""
    with contextlib.redirect_stdout(io.StringIO()):
        return run_from_dir(str(HERE / "dwb_cust_asset_d"), include_dq=True, channel="evidence")


def build_pack() -> dict:
    """逆向技能建包 + 本体技能加载（挂上空的数据证据）——测试里拿到的 pack 与 CLI 链路同形。"""
    pack = ep.build_pack(core_of_fixture())
    pack["data_evidence"] = {"checks": [], "rows": None, "fields": {}, "errors": []}
    return pack


def log_all_checks(pack: dict, con) -> list:
    """像模型一样把做过的检查逐笔记账，返回记录条目列表（pack 的数据证据随之回填）。

    先记账可选的基础画像（S001 记 row_count，其余 7 条并成一笔 profile），再记模型自己决定的检查。
    """
    script = ovc.build_profile_script(pack)
    tables = run_sql_text(con, ovc.render_script_sql(script))
    entries = [ovc.make_check(pack, "row_count", [], "范围内的总行数（基础画像脚本 S001）",
                              script["statements"][0]["sql"], [tables["S001"]])]
    entries.append(ovc.make_check(
        pack, "profile", [], "全列基础画像（基础画像脚本 S002 起，共 7 条）",
        "（见 profile.sql）", [tables[k] for k in sorted(tables) if k != "S001"]))
    for c in MODEL_CHECKS:
        entries.append(ovc.make_check(pack, c["check"], c["fields"], c["purpose"], c["sql"],
                                      [run_sql(con, c["sql"])]))
    ovc.judge_checks(pack, entries)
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

    # 逆向技能导出的证据包（generated_at 归一，其余逐字节同 save_pack 的产物）
    exported = ep.build_pack(core_of_fixture())
    exported["generated_at"] = "2026-01-01 00:00:00"
    (expected / "pack.json").write_text(
        json.dumps(exported, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    pack = build_pack()
    (expected / "summary.md").write_text(ov.render_summary(pack), encoding="utf-8")
    (expected / "profile.sql").write_text(
        _norm_sql(ovc.render_script_sql(ovc.build_profile_script(pack))), encoding="utf-8")

    static_card = reference_card(pack)
    errors = oc.validate_card(static_card, pack)
    assert not errors, errors
    assert oc.card_status(static_card, pack)["status"] == "draft"
    (expected / "asset_manual.static.md").write_text(
        _norm_time(oc.render_manual(static_card, pack)), encoding="utf-8")

    con = make_db()
    log_all_checks(pack, con)
    assert ovc.mandatory_status(pack, static_card["row_type"]["grain_fields"])["verified"]
    (expected / "verification_report.md").write_text(
        ovc.render_verification_report(pack, static_card["row_type"]["grain_fields"]), encoding="utf-8")

    card = reference_card(pack, with_data=True)
    errors = oc.validate_card(card, pack)
    assert not errors, errors
    assert oc.card_status(card, pack)["status"] == "verified"
    (expected / "asset_manual.verified.md").write_text(
        _norm_time(oc.render_manual(card, pack)), encoding="utf-8")
    print(f"黄金快照已更新: {expected}")


if __name__ == "__main__":
    main()
