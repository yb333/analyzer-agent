"""生成/更新黄金快照（expected/ 之下）。

    python3 tests/fixtures/semantic/_golden.py

产出：
    summary.md                 概要
    profile.sql / targeted.sql 剖析脚本与专项脚本（默认 dws 方言）
    verification_report.md     数据回填后的验证报告（sqlite 假库执行）
    asset_manual.static.md     参考卡（静态）渲染的说明书
    asset_manual.verified.md   参考卡（数据回填后）渲染的说明书
时间戳行已归一化，测试里拿 CLI 的实际产出与这些文件逐行比对。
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
from _sqlite_sim import make_db, run_script  # noqa: E402


def build_pack() -> dict:
    with contextlib.redirect_stdout(io.StringIO()):
        core = run_from_dir(str(HERE / "dwb_cust_asset_d"), include_dq=True, channel="semantic")
    return ev.build_pack(core)


def _norm_time(md: str) -> str:
    return re.sub(r"生成时间 \d{4}-\d\d-\d\d \d\d:\d\d", "生成时间 <T>", md)


def main() -> None:
    expected = HERE / "expected"
    expected.mkdir(exist_ok=True)
    pack = build_pack()
    (expected / "summary.md").write_text(ev.render_summary(pack), encoding="utf-8")
    script = sv.build_profile_script(pack)
    targeted = sv.build_targeted_script(pack)
    (expected / "profile.sql").write_text(sv.render_script_sql(script), encoding="utf-8")
    (expected / "targeted.sql").write_text(sv.render_script_sql(targeted), encoding="utf-8")

    static_card = reference_card(pack)
    errors = sc.validate_card(static_card, pack)
    assert not errors, errors
    assert sc.card_status(static_card, pack)["status"] == "draft"
    (expected / "asset_manual.static.md").write_text(
        _norm_time(sc.render_manual(static_card, pack)), encoding="utf-8")

    con = make_db()
    sv.merge_results(pack, run_script(con, script))
    sv.merge_results(pack, run_script(con, targeted))
    assert sv.mandatory_status(pack)["verified"]
    (expected / "verification_report.md").write_text(sv.render_verification_report(pack), encoding="utf-8")

    card = reference_card(pack, with_data=True)
    errors = sc.validate_card(card, pack)
    assert not errors, errors
    assert sc.card_status(card, pack)["status"] == "verified"
    (expected / "asset_manual.verified.md").write_text(
        _norm_time(sc.render_manual(card, pack)), encoding="utf-8")
    print(f"黄金快照已更新: {expected}")


if __name__ == "__main__":
    main()
