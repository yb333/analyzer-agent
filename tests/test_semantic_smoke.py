"""语义流水线冒烟：既有全部 analyzer fixture（41 个 case）逐个走一遍工具侧。

每个 case 只有一份 execution_tasks.xlsx（无 DDL/DQ/LTS），是最贫瘠的输入形态。
要证的是工具侧的鲁棒性（工具只出事实，判断归模型）：不崩、证据包能建、概要与字段清单
能渲染、空骨架除了「还没填」只剩「字段没归属」、可选的基础画像脚本只读。
形态的丰富度由 tests/fixtures/semantic/dwb_cust_asset_d 负责。

运行:
    pytest tests/test_semantic_smoke.py -v
"""

import contextlib
import io
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ANALYZER_REF = PROJECT_ROOT / "dws-pipeline-analyzer" / "references"
CASES = sorted((PROJECT_ROOT / "tests" / "fixtures" / "analyzer").glob("case_*/execution_tasks.xlsx"))
sys.path.insert(0, str(ANALYZER_REF))

import semantic_card as sc  # noqa: E402
import semantic_evidence as ev  # noqa: E402
import semantic_verify as sv  # noqa: E402
from pipeline_core import run_from_dir  # noqa: E402

assert len(CASES) >= 40, f"analyzer fixture 数量异常：{len(CASES)}"


def _pack(xlsx: Path, tmp: Path) -> dict:
    d = tmp / xlsx.parent.name
    d.mkdir(exist_ok=True)
    shutil.copy(xlsx, d / "execution_tasks.xlsx")
    with contextlib.redirect_stdout(io.StringIO()):
        core = run_from_dir(str(d), include_dq=True, channel="semantic")
    return ev.build_pack(core)


@pytest.mark.parametrize("xlsx", CASES, ids=[p.parent.name for p in CASES])
def test_tool_side_is_sound_on_every_case(xlsx):
    pack = _pack(xlsx, Path(tempfile.mkdtemp(prefix="sem_smoke_")))
    assert pack["fields"], "证据包一个字段都没有"
    names = [f["name"] for f in pack["fields"]]
    assert len(names) == len(set(names)), "同名列没有去重"
    for f in pack["families"]:
        assert len(f["member_ids"]) >= 2 and f["basis"]
    summary = ev.render_summary(pack)
    assert "## 工具线索" in summary and summary.index("## 键与约束（事实）") < summary.index("## 工具线索")
    listing = ev.render_fields(ev.filter_fields(pack), total=len(pack["fields"]), expressions=True)
    assert f"筛出 {len(pack['fields'])} 列" in listing
    errs = sc.validate_card(sc.card_skeleton(pack), pack)
    assert {e["rule"] for e in errs} <= {"形状", "守恒"}, errs
    script = sv.build_profile_script(pack)
    sv.ensure_readonly(script)
    sv.render_script_sql(script)
    assert len(script["statements"]) == 1 + (len(pack["fields"]) + sv.PROFILE_CHUNK - 1) // sv.PROFILE_CHUNK


def test_multi_scenario_and_dual_chain_dedupe(tmp_path):
    """多个步骤写同一张目标表（多场景分区 / 全量+增量双链）：同名列只留一条，记下全部产出步骤。"""
    root = PROJECT_ROOT / "tests" / "fixtures" / "analyzer"
    multi = _pack(root / "case_20_multi_scenario_3" / "execution_tasks.xlsx", tmp_path)
    assert [f["name"] for f in multi["fields"]] == ["id", "total"]
    assert len(multi["fields"][0]["producing_steps"]) == 3
    assert len(multi["fields"][0]["expressions_by_step"]) == 3
    assert "多场景或双链" in ev.inspect_pack(multi, field="id")

    dual = _pack(root / "case_33_dual_chain" / "execution_tasks.xlsx", tmp_path)
    assert [f["name"] for f in dual["fields"]] == [
        "cust_id", "acct_no", "cust_level", "crt_cycle_id", "dw_last_update_date"]
    assert [c["names"] for c in dual["skeleton"]["identity_candidates"]] == [["cust_id"]]
    assert dual["skeleton"]["row_type_hint"]["kind"] == "object"          # MERGE → 当前态
    by_id = {f["id"]: f["name"] for f in dual["fields"]}
    assert [by_id[i] for i in dual["skeleton"]["technical_field_ids"]] == [
        "crt_cycle_id", "dw_last_update_date"]                              # 批次变量列算技术列


def test_append_with_event_time_is_event(tmp_path):
    root = PROJECT_ROOT / "tests" / "fixtures" / "analyzer"
    pack = _pack(root / "case_32_emp_real_sql" / "execution_tasks.xlsx", tmp_path)
    assert pack["skeleton"]["row_type_hint"]["kind"] == "event"
