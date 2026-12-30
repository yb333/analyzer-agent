"""知识草稿冒烟：既有全部 analyzer fixture（41 个 case）逐个走一遍「引擎落草稿 → 本体技能消费」。

每个 case 只有一份 execution_tasks.xlsx（无 DDL/DQ/LTS），是最贫瘠的输入形态。
要证的是两件事：引擎对任何制品都能落出知识草稿（不崩、每列都有全链路标记与签名）；
本体技能对任何草稿都能消费（读回、概要与字段清单能渲染、空骨架只有「核心没写 + 列没归族」的缺口、
说明书照样能出、画像脚本只读）。本体技能不解析 SQL：边界上只经过 knowledge_draft.json 这一个文件。
形态的丰富度由 tests/fixtures/ontology/dwb_cust_asset_d 负责。

运行:
    pytest tests/test_ontology_draft_smoke.py -v
"""

import contextlib
import io
import json
import re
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

import ontology_checks as ovc  # noqa: E402
import ontology_manual as om  # noqa: E402
import ontology_view as ov  # noqa: E402
from pipeline_core import run_from_dir  # noqa: E402

assert len(CASES) >= 40, f"analyzer fixture 数量异常：{len(CASES)}"


def _asset_dir(xlsx: Path, tmp: Path) -> Path:
    """像 /analyze 一样：引擎跑一遍，知识草稿落到 {规则组英文名}/_internal/，返回资产目录。"""
    src = tmp / "in" / xlsx.parent.name
    src.mkdir(parents=True)
    shutil.copy(xlsx, src / "execution_tasks.xlsx")
    with contextlib.redirect_stdout(io.StringIO()):
        core = run_from_dir(str(src), include_dq=True, channel="evidence")
    knowledge = core["knowledge"]
    knowledge.get("meta", {}).pop("_timings", None)
    group_en = re.sub(r'[<>:"/\\|?*\s]', "_", (core["raw"].get("rule_group_en") or "").strip()
                      or knowledge["meta"]["target_table"] or "output")
    asset_dir = tmp / "out" / group_en
    (asset_dir / "_internal").mkdir(parents=True)
    (asset_dir / "_internal" / "knowledge_draft.json").write_text(
        json.dumps(knowledge, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
    return asset_dir


def _dossier(xlsx: Path) -> dict:
    return ov.load_dossier(_asset_dir(xlsx, Path(tempfile.mkdtemp(prefix="ont_smoke_"))))


@pytest.mark.parametrize("xlsx", CASES, ids=[p.parent.name for p in CASES])
def test_draft_round_trip_and_consumable_on_every_case(xlsx):
    d = _dossier(xlsx)
    assert d["fields"], "草稿一个字段都没有"
    assert d["data_evidence"] == {"checks": [], "profile": None, "rows": None, "fields": {}, "facts": {}, "raw": {}, "statements": {},
                                  "errors": [], "surprises": []}
    names = [f["name"] for f in d["fields"]]
    assert len(names) == len(set(names)), "同名列没有去重"
    assert all(f["lineage_kind"] and isinstance(f["signature"], str) for f in d["fields"])
    for t in d["templates"]:                              # 「表达式模板相同的列」只是事实：同签名、同来源、至少两列
        assert len(t["member_ids"]) >= 2 and len({f["signature"] for f in d["fields"] if f["id"] in t["member_ids"]}) == 1
    summary = ov.render_dossier(d)
    for head in ("## 资产（事实）", "## 步骤与取数事实", "## 列的构成（事实）", "## 键与约束（事实）",
                 "## 关联（事实", "## 工具线索（仅供参考", "## 数据检查"):
        assert head in summary, head
    assert summary.index("## 键与约束（事实）") < summary.index("## 工具线索")
    assert "- 未提供 DDL" in summary and "- 质量规则：未提供 DQ 制品" in summary
    listing = ov.render_columns(ov.filter_columns(d), total=len(d["fields"]), expressions=True, dossier=d)
    assert f"筛出 {len(d['fields'])} 列" in listing
    for f in d["fields"]:                                   # 每一列都能单独探查
        assert ov.inspect_dossier(d, field=f["id"]).startswith(f"# 字段 {f['id']}：")
    sk = om.manual_skeleton(d)
    result = om.check_manual(sk, d)                      # 骨架：缺口只在核心项和「列没归族」，照样能渲染
    prefilled = {i for g in sk["catalog"]["groups"] for i in g["fields"]}
    assert len(sk["catalog"]["roles"]) == len(d["fields"])                    # 每列都预填了一个角色
    assert result["status"] == "draft"
    assert all(r["where"].startswith("catalog.groups[") and r["where"].endswith((".name", ".meaning"))
               for r in result["reminders"]), result["reminders"]           # 只提醒预填簇的业务名、含义
    assert {g["where"] for g in result["gaps"]} <= {
        "row.one_sentence", "row.subject", "row.kind", "row.grain_fields", "catalog.groups"}
    assert "row.grain_fields" in {g["where"] for g in result["gaps"]}
    unassigned = [g for g in result["gaps"] if g["where"] == "catalog.groups"]
    if len(prefilled) < len(d["fields"]):                 # 预填的簇没覆盖全部列时，剩下的列报一次缺口
        assert unassigned[0]["message"].startswith(f"{len(d['fields']) - len(prefilled)} 列没有归进任何族：")
    else:
        assert not unassigned
    full = om.materialize(sk, d)                          # 说明书只有 JSON：骨架也能落成 JSON（网页从它渲染）
    assert full["row"]["one_sentence"] == "" and full["status"] == "draft"
    script = ovc.build_profile_script(d)
    ovc.ensure_readonly(script)
    ovc.render_script_sql(script)
    # 全景第一步 prepare 时出全：行数 + 每 20 列一条的列指标 + 候选粒度键分析（DDL 就能定的），全是必做 P0
    assert len([s for s in script["statements"] if s["kind"] in ("rows", "columns")]) == \
        1 + (len(d["fields"]) + ovc.PROFILE_CHUNK - 1) // ovc.PROFILE_CHUNK
    assert all(s["tier"] == "must" and s["priority"] == 0 for s in script["statements"])
    assert script["plan"]["upfront"] == len(script["statements"])


def test_multi_scenario_and_dual_chain_dedupe():
    """多个步骤写同一张目标表（多场景分区 / 全量+增量双链）：同名列只留一条，记下全部产出步骤。"""
    root = PROJECT_ROOT / "tests" / "fixtures" / "analyzer"
    multi = _dossier(root / "case_20_multi_scenario_3" / "execution_tasks.xlsx")
    assert [f["name"] for f in multi["fields"]] == ["id", "total"]
    assert len(multi["fields"][0]["producing_steps"]) == 3
    assert len(multi["fields"][0]["expressions_by_step"]) == 3
    assert ov.inspect_dossier(multi, field="id").count("- 表达式（step_") == 3

    dual = _dossier(root / "case_33_dual_chain" / "execution_tasks.xlsx")
    assert [f["name"] for f in dual["fields"]] == [
        "cust_id", "acct_no", "cust_level", "crt_cycle_id", "dw_last_update_date"]
    assert dual["skeleton"]["identity_candidates"] == []                  # 无 DDL、无 GROUP BY：身份靠模型读 MERGE ON
    assert len(dual["skeleton"]["merge_steps"]) == 1
    step = ov.inspect_dossier(dual, step=dual["skeleton"]["merge_steps"][0])
    assert "MERGE 写入：上面 ON 条件里的列就是这一行的身份" in step and "f.cust_id = t.cust_id" in step
    assert dual["skeleton"]["row_type_hint"]["kind"] == "object"          # MERGE → 当前态
    by_id = {f["id"]: f["name"] for f in dual["fields"]}
    assert [by_id[i] for i in dual["skeleton"]["technical_field_ids"]] == [
        "crt_cycle_id", "dw_last_update_date"]                              # 批次变量列算技术列


def test_append_with_event_time_is_event():
    root = PROJECT_ROOT / "tests" / "fixtures" / "analyzer"
    assert _dossier(root / "case_32_emp_real_sql" / "execution_tasks.xlsx")["skeleton"]["row_type_hint"]["kind"] == "event"
