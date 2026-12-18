"""语义流水线冒烟：既有全部 analyzer fixture（41 个 case）逐个走一遍。

每个 case 只有一份 execution_tasks.xlsx（无 DDL/DQ/LTS），是最贫瘠的输入形态。
要证的是鲁棒性：不崩、证据包能建、概要能渲染、卡模板只差业务名（形式校验只报「形状」）、
剖析脚本全部只读。形态的丰富度由 tests/fixtures/semantic/dwb_cust_asset_d 负责。

运行:
    pytest tests/test_semantic_smoke.py -v
"""

import contextlib
import io
import shutil
import sys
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


def _tmp():
    import tempfile
    return Path(tempfile.mkdtemp(prefix="sem_smoke_"))


@pytest.mark.parametrize("xlsx", CASES, ids=[p.parent.name for p in CASES])
def test_template_is_structurally_sound_on_every_case(xlsx):
    pack = _pack(xlsx, _tmp())
    assert pack["fields"], "证据包一个字段都没有"
    names = [f["name"] for f in pack["fields"]]
    assert len(names) == len(set(names)), "同名列没有去重"
    for f in pack["families"]:
        assert len(f["member_ids"]) >= 2 and f["basis"]
    ev.render_summary(pack)
    tpl = sc.card_template(pack)
    errs = sc.validate_card(tpl, pack)
    assert {e["rule"] for e in errs} <= {"形状"}, errs     # 只差业务名与一句话
    for script in (sv.build_profile_script(pack), sv.build_targeted_script(pack)):
        sv.ensure_readonly(script)
        sv.render_script_sql(script)


def test_multi_scenario_and_dual_chain_dedupe(tmp_path):
    """多个步骤写同一张目标表（多场景分区 / 全量+增量双链）：同名列只留一条，记下全部产出步骤。"""
    root = PROJECT_ROOT / "tests" / "fixtures" / "analyzer"
    multi = _pack(root / "case_20_multi_scenario_3" / "execution_tasks.xlsx", tmp_path)
    assert [f["name"] for f in multi["fields"]] == ["id", "total"]
    assert len(multi["fields"][0]["producing_steps"]) == 3
    assert len(multi["fields"][0]["expressions_by_step"]) == 3
    assert "由 3 个步骤写入" in ev.inspect_pack(multi, field="id")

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
