#!/usr/bin/env python3
"""semantic —— 资产说明书（语义视角）入口。

制品目录 → 静态证据包（六维证据 + 骨架候选 + 族候选）→ 数据验证（剖析脚本由本工具写好，
模型经库访问能力执行后把结果转录回来）→ 本体卡（模型起草，工具做形式校验）→ 说明书初稿。

分工：工具出证据、模型出语义、人出裁决。引擎不连库；边界是文件和命令行，
不依赖任何 agent 平台的斜杠命令。

用法（--stage 省略时 = all：取证 + 概要 + 剖析脚本 + 卡模板）:
    python run.py semantic --dir {制品目录} --output ./output/
    python run.py semantic --dir {制品目录} --output ./output/ --stage schema
    python run.py semantic --dir {制品目录} --output ./output/ --stage inspect --family G01
    python run.py semantic --dir {制品目录} --output ./output/ --stage profile [--dialect dws|oracle] [--scope "data_date = '2026-12-18'"]
    python run.py semantic --dir {制品目录} --output ./output/ --stage targeted
    python run.py semantic --dir {制品目录} --output ./output/ --stage merge [--results 路径]
    python run.py semantic --dir {制品目录} --output ./output/ --stage validate [--card 路径]
    python run.py semantic --dir {制品目录} --output ./output/ --stage render [--card 路径] [--round 1]

产物（{output}/{规则组英文名}/_internal/semantic/ 之下，说明书在上一级根目录）:
    pack.json               证据包（工具产；数据证据回填也在这里）
    summary.md              概要（模型每次都读）
    card_template.json      已填好骨架的卡模板（模型另存为 card.json 再改）
    profile.sql             通用剖析脚本（行数/列画像/粒度/分类取值）
    profile_results.json    结果模板 → 模型执行后如实转录
    targeted.sql            专项验证脚本（引用完整性/基数）
    targeted_results.json   结果模板
    verification_report.md  数据验证报告（merge 后）
    card.json               本体卡（模型产）
    ../asset_manual.md      资产说明书（语义视角）初稿

退出码：0 成功 / 1 制品问题或形式校验不过 / 2 参数错误。

Author: 院博
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

from pipeline_core import AssemblyError, run_from_dir  # noqa: E402
from inputs import assemble_artifact_dir  # noqa: E402
from analyzer import read_excel  # noqa: E402
import semantic_card as sc  # noqa: E402
import semantic_evidence as ev  # noqa: E402
import semantic_verify as sv  # noqa: E402

STAGES = ("all", "pack", "profile", "targeted", "merge", "validate", "render", "inspect", "schema")


def _record(stage: str, status: str, asset: str = "") -> None:
    """运营埋点（全程吞异常——绝不影响交付）。"""
    try:
        from usage import record as _rec
        _rec({"command": "semantic", "stage": stage, "status": status, "asset": asset})
    except Exception:
        pass


def _asset_dir_name(dir_path: str) -> str:
    """输出子目录名：规则组英文名 → 规则组编码 → output（与 analyze 的目录约定一致）。"""
    try:
        asm = assemble_artifact_dir(dir_path)
        raw = read_excel(asm["execution_tasks"])
        name = ((raw.get("rule_group_en") or "").strip()
                or (raw.get("rule_group_code") or "").strip() or "output")
    except Exception:
        return "output"
    return re.sub(r'[<>:"/\\|?*\s]', "_", name)


def _paths(args) -> tuple:
    out_dir = Path(args.output) / _asset_dir_name(args.dir)
    sem_dir = out_dir / "_internal" / "semantic"
    return out_dir, sem_dir


def _load_pack(sem_dir: Path) -> dict:
    p = sem_dir / "pack.json"
    if not p.exists():
        print(f"错误: 找不到证据包 {p}——先运行 `python run.py semantic --dir ... --output ...`（stage all）",
              file=sys.stderr)
        sys.exit(2)
    return ev.load_pack(p)


def _load_card(args, sem_dir: Path) -> dict:
    p = Path(args.card) if args.card else sem_dir / "card.json"
    if not p.exists():
        print(f"错误: 找不到本体卡 {p}——把 card_template.json 另存为 card.json，按 `--stage schema` "
              f"的说明填好后重试", file=sys.stderr)
        sys.exit(2)
    return sc.load_card(p)


def stage_pack(args) -> dict:
    t0 = time.time()
    try:
        core = run_from_dir(args.dir, include_dq=True, channel="semantic",
                            entry_title="=== 资产说明书（semantic 入口）===")
    except AssemblyError as e:
        print(str(e), file=sys.stderr)
        sys.exit(1)
    pack = ev.build_pack(core)
    _, sem_dir = _paths(args)
    sem_dir.mkdir(parents=True, exist_ok=True)
    ev.save_pack(pack, sem_dir / "pack.json")
    (sem_dir / "summary.md").write_text(ev.render_summary(pack), encoding="utf-8")
    sc.save_card(sc.card_template(pack), sem_dir / "card_template.json")
    n_fam = len(pack["families"])
    covered = sum(len(f["member_ids"]) for f in pack["families"])
    print(f"取证完成：字段 {len(pack['fields'])} 列 → 族 {n_fam} 个（覆盖 {covered} 列）+ 例外 "
          f"{len(pack['fields']) - covered} 列；身份候选 {len(pack['skeleton']['identity_candidates'])} 个"
          f"（{time.time() - t0:.1f}s）")
    for label, name in (("pack", "pack.json"), ("summary", "summary.md"), ("card_template", "card_template.json")):
        print(f"{label}: {sem_dir / name}")
    return pack


def _write_script(pack: dict, sem_dir: Path, kind: str, dialect: str, scope: str) -> Path:
    """落盘脚本与结果模板（结果文件已存在时不覆盖——里面可能有已转录的结果）。"""
    script = (sv.build_profile_script if kind == "profile" else sv.build_targeted_script)(
        pack, dialect, scope)
    sql_path = sem_dir / f"{kind}.sql"
    sql_path.write_text(sv.render_script_sql(script), encoding="utf-8")
    results_path = sem_dir / f"{kind}_results.json"
    if not results_path.exists():
        sv.save_json(sv.render_results_template(script), results_path)
    return sql_path


def stage_profile(args, kind: str = "profile") -> None:
    _, sem_dir = _paths(args)
    pack = _load_pack(sem_dir)
    sql_path = _write_script(pack, sem_dir, kind, args.dialect or "", args.scope or "")
    print(f"{kind} 脚本已生成（方言 {args.dialect or pack['provenance'].get('dialect') or 'dws'}；"
          f"范围 {args.scope or '全表'}）: {sql_path}")
    print(f"结果文件（已存在则不覆盖）: {sem_dir / f'{kind}_results.json'}")


def stage_merge(args) -> None:
    _, sem_dir = _paths(args)
    pack = _load_pack(sem_dir)
    results_path = Path(args.results) if args.results else sem_dir / "profile_results.json"
    if not results_path.exists():
        print(f"错误: 找不到结果文件 {results_path}——先执行脚本并把结果转录进去", file=sys.stderr)
        sys.exit(2)
    results = sv.load_results(results_path)
    de = sv.merge_results(pack, results)
    ev.save_pack(pack, sem_dir / "pack.json")
    (sem_dir / "verification_report.md").write_text(sv.render_verification_report(pack), encoding="utf-8")
    ms = sv.mandatory_status(pack)
    done = sum(1 for s in (results.get("statements") or {}).values() if s.get("status") == "ok")
    rows = de.get("rows")
    rows_txt = str(int(rows)) if isinstance(rows, float) and rows.is_integer() else str(rows)
    print(f"已回填 {done} 条语句的结果；行数 {rows_txt}；必验项"
          f"（剖析 {'齐' if ms['profile'] else '缺'} / 粒度 {'齐' if ms['grain'] else '缺'}）")
    for e in de.get("errors") or []:
        print(f"  [失败] {e.get('statement')}: {e.get('error')}", file=sys.stderr)
    print(f"report: {sem_dir / 'verification_report.md'}")


def stage_validate(args) -> None:
    _, sem_dir = _paths(args)
    pack = _load_pack(sem_dir)
    card = _load_card(args, sem_dir)
    errors = sc.validate_card(card, pack)
    st = sc.card_status(card, pack, errors)
    print(sc.format_errors(errors))
    print(f"状态: {st['status']}" + ("" if st["mandatory"]["verified"] else
                                    "（必验项未齐：数据验证尚未完成，卡只能停在草稿）"))
    if errors:
        sys.exit(1)


def stage_render(args) -> None:
    out_dir, sem_dir = _paths(args)
    pack = _load_pack(sem_dir)
    card = _load_card(args, sem_dir)
    errors = sc.validate_card(card, pack)
    if errors:
        print(sc.format_errors(errors), file=sys.stderr)
        print("形式校验未通过，不出说明书——先 `--stage validate` 修正卡", file=sys.stderr)
        sys.exit(1)
    out_dir.mkdir(parents=True, exist_ok=True)
    md = sc.render_manual(card, pack, round_no=args.round)
    path = out_dir / "asset_manual.md"
    path.write_text(md, encoding="utf-8")
    st = sc.card_status(card, pack, errors)
    print(f"manual: {path}（状态 {st['status']}）")


def stage_inspect(args) -> None:
    _, sem_dir = _paths(args)
    pack = _load_pack(sem_dir)
    text = ev.inspect_pack(pack, family=args.family or "", field=args.field or "", search=args.search or "")
    print(text)
    if text.startswith("未找到"):
        sys.exit(1)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="资产说明书（语义视角）入口：制品目录 → 证据包 → 数据验证 → 本体卡 → 说明书初稿")
    p.add_argument("--dir", default="", help="制品目录（该资产全部原始制品；术加制品包必需，LTS/DQ/DDL 可选）。schema 阶段可不填")
    p.add_argument("--output", default="./output/", help="输出基础目录（其下按规则组英文名建子目录）")
    p.add_argument("--stage", default="all", choices=STAGES, help="阶段（省略=all：取证+概要+剖析脚本+卡模板）")
    p.add_argument("--dialect", default="", help="剖析脚本方言：dws（默认，LIMIT）| oracle（FETCH FIRST）")
    p.add_argument("--scope", default="", help="剖析范围：目标表上的 WHERE 谓词文本，如 \"data_date = '2026-12-18'\"（大表建议限定分区）")
    p.add_argument("--results", default="", help="merge：结果文件路径（默认 profile_results.json）")
    p.add_argument("--card", default="", help="validate/render：本体卡路径（默认 card.json）")
    p.add_argument("--family", default="", help="inspect：族编号，如 G01")
    p.add_argument("--field", default="", help="inspect：字段编号或列名，如 F012 / cust_id")
    p.add_argument("--search", default="", help="inspect：关键字（列名/中文名/表达式）")
    p.add_argument("--round", type=int, default=1, help="render：第几轮（写进抬头）")
    return p


def main():
    parser = build_parser()
    args = parser.parse_args()
    if args.stage != "schema" and not args.dir:
        parser.error("--dir 必填（制品目录）")
    t0, stage = time.time(), args.stage
    try:
        if stage == "schema":
            print(sc.card_schema_doc())
        elif stage == "all":
            pack = stage_pack(args)
            _, sem_dir = _paths(args)
            _write_script(pack, sem_dir, "profile", args.dialect, args.scope)
            print(f"profile: {sem_dir / 'profile.sql'}")
            print(f"profile_results: {sem_dir / 'profile_results.json'}")
        elif stage == "pack":
            stage_pack(args)
        elif stage == "profile":
            stage_profile(args, "profile")
        elif stage == "targeted":
            stage_profile(args, "targeted")
        elif stage == "merge":
            stage_merge(args)
        elif stage == "validate":
            stage_validate(args)
        elif stage == "render":
            stage_render(args)
        elif stage == "inspect":
            stage_inspect(args)
    except SystemExit as e:
        _record(stage, "ok" if e.code in (0, None) else "error")
        raise
    _record(stage, "ok", asset=_asset_dir_name(args.dir) if args.dir else "")


if __name__ == "__main__":
    main()
