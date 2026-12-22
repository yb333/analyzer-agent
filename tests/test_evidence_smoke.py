"""证据包契约冒烟：既有全部 analyzer fixture（41 个 case）逐个走一遍「逆向技能导出 → 本体技能消费」。

每个 case 只有一份 execution_tasks.xlsx（无 DDL/DQ/LTS），是最贫瘠的输入形态。
要证的是两件事：逆向技能对任何制品都能建出证据包（不崩、每列有事实）；本体技能对任何
证据包都能消费（落盘再读回、概要与字段清单能渲染、空骨架只有「字段没归属」、画像脚本只读）。
工具只出事实，判断归模型。形态的丰富度由 tests/fixtures/ontology/dwb_cust_asset_d 负责。

运行:
    pytest tests/test_evidence_smoke.py -v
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
ONTOLOGY_REF = PROJECT_ROOT / "dws-asset-ontology" / "references"
CASES = sorted((PROJECT_ROOT / "tests" / "fixtures" / "analyzer").glob("case_*/execution_tasks.xlsx"))
sys.path.insert(0, str(ANALYZER_REF))
sys.path.insert(0, str(ONTOLOGY_REF))

import evidence_pack as ep  # noqa: E402
import ontology_card as oc  # noqa: E402
import ontology_checks as ovc  # noqa: E402
import ontology_view as ov  # noqa: E402
from pipeline_core import run_from_dir  # noqa: E402

assert len(CASES) >= 40, f"analyzer fixture 数量异常：{len(CASES)}"


def _pack(xlsx: Path, tmp: Path) -> dict:
    d = tmp / xlsx.parent.name
    d.mkdir(exist_ok=True)
    shutil.copy(xlsx, d / "execution_tasks.xlsx")
    with contextlib.redirect_stdout(io.StringIO()):
        core = run_from_dir(str(d), include_dq=True, channel="evidence")
    return ep.build_pack(core)


@pytest.mark.parametrize("xlsx", CASES, ids=[p.parent.name for p in CASES])
def test_pack_round_trip_and_consumable_on_every_case(xlsx, tmp_path):
    pack = _pack(xlsx, Path(tempfile.mkdtemp(prefix="ev_smoke_")))
    assert pack["fields"], "证据包一个字段都没有"
    assert pack["schema_version"] == ov.PACK_SCHEMA_VERSION
    names = [f["name"] for f in pack["fields"]]
    assert len(names) == len(set(names)), "同名列没有去重"
    for f in pack["families"]:
        assert len(f["member_ids"]) >= 2 and f["basis"]
    # 逆向技能落盘 → 本体技能读回：边界上只经过这一个文件
    path = ep.save_pack(pack, tmp_path / xlsx.parent.name / "pack.json")
    loaded = ov.load_pack(path)
    assert loaded["data_evidence"] == {"checks": [], "rows": None, "fields": {}, "errors": []}
    summary = ov.render_summary(loaded)
    assert "## 工具线索" in summary and summary.index("## 键与约束（事实）") < summary.index("## 工具线索")
    listing = ov.render_fields(ov.filter_fields(loaded), total=len(loaded["fields"]), expressions=True,
                               pack=loaded)
    assert f"筛出 {len(loaded['fields'])} 列" in listing
    errs = oc.validate_card(oc.card_skeleton(loaded), loaded)
    assert {e["rule"] for e in errs} <= {"形状", "守恒"}, errs
    script = ovc.build_profile_script(loaded)
    ovc.ensure_readonly(script)
    ovc.render_script_sql(script)
    assert len(script["statements"]) == 1 + (len(loaded["fields"]) + ovc.PROFILE_CHUNK - 1) // ovc.PROFILE_CHUNK


def test_multi_scenario_and_dual_chain_dedupe(tmp_path):
    """多个步骤写同一张目标表（多场景分区 / 全量+增量双链）：同名列只留一条，记下全部产出步骤。"""
    root = PROJECT_ROOT / "tests" / "fixtures" / "analyzer"
    multi = _pack(root / "case_20_multi_scenario_3" / "execution_tasks.xlsx", tmp_path)
    assert [f["name"] for f in multi["fields"]] == ["id", "total"]
    assert len(multi["fields"][0]["producing_steps"]) == 3
    assert len(multi["fields"][0]["expressions_by_step"]) == 3
    assert "多场景或双链" in ov.inspect_pack(multi, field="id")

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
