#!/usr/bin/env python3
"""semantic —— 资产说明书（语义视角）入口。

制品目录 → 证据（工具）→ 模型分析：看证据、自己判断、哪里有疑问就自己写 SQL 去查、
把每次检查记一笔（工具判主张、留证）→ 模型写本体卡 → 工具做形式校验 → 说明书初稿。

分工原则：确定性的动作、能完全准确反映现状的，交给脚本；判断归模型。
- 工具给的是**事实**：每列的来源、表达式、类型、约束、怎么被使用。族、角色、行类型只作线索。
- 工具起草一份**可选**的基础画像 SQL（行数 + 各列非空数/去重数/最小最大，纯统计），跑不跑模型定。
- 数据检查由模型主导：模型自己写 SQL、经库访问能力执行，再用 `--stage log` 记录；
  工具按检查类型认结果列别名，从原始数字判断主张成不成立。
- 引擎不连库；边界是文件和命令行，不依赖任何 agent 平台的斜杠命令。

用法:
    python run.py semantic --dir {制品目录} --output ./output/                 # 取证 + 概要 + 可选画像脚本 + 空卡骨架
    python run.py semantic --dir {制品目录} --output ./output/ --stage fields [--from 表] [--transform pivot] [--usage join] [--json]
    python run.py semantic --dir {制品目录} --output ./output/ --stage inspect --field F012
    python run.py semantic --stage schema            # 卡的结构（--dir 可不填）
    python run.py semantic --stage checks            # 数据检查的记录约定（--dir 可不填）
    python run.py semantic --dir … --output … --stage log --check unique --fields F001,F128 \\
        --purpose "…" --sql "SELECT …" --result-file r.txt
    python run.py semantic --dir … --output … --stage report          # 重判全部检查记录，出报告
    python run.py semantic --dir … --output … --stage validate [--card 路径]
    python run.py semantic --dir … --output … --stage render [--card 路径] [--round 1]

产物（{output}/{规则组英文名}/_internal/semantic/ 之下，说明书在上一级根目录）:
    pack.json               证据包（工具产；数据证据回填也在这里）
    summary.md              概要：事实在前，工具线索在后
    profile.sql             可选基础画像脚本（纯统计）
    card_skeleton.json      空卡骨架（另存为 card.json 再写）
    data_log.jsonl          数据检查记录（一行一条，--stage log 追加）
    verification_report.md  数据检查报告
    card.json               本体卡（模型产）
    ../asset_manual.md      资产说明书（语义视角）初稿

退出码：0 成功 / 1 制品问题或形式校验不过 / 2 参数错误（含检查记录不合约）。

Author: 院博
"""

from __future__ import annotations

import argparse
import json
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

STAGES = ("all", "pack", "profile", "fields", "inspect", "schema", "checks", "log", "report",
          "validate", "render")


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
    return out_dir, out_dir / "_internal" / "semantic"


def _load_pack(sem_dir: Path) -> dict:
    p = sem_dir / "pack.json"
    if not p.exists():
        print(f"错误: 找不到证据包 {p}——先运行 `python run.py semantic --dir ... --output ...`",
              file=sys.stderr)
        sys.exit(2)
    return ev.load_pack(p)


def _load_card(args, sem_dir: Path) -> dict:
    p = Path(args.card) if args.card else sem_dir / "card.json"
    if not p.exists():
        print(f"错误: 找不到本体卡 {p}——把 card_skeleton.json 另存为 card.json，按 `--stage schema` "
              f"的说明写好后重试", file=sys.stderr)
        sys.exit(2)
    return sc.load_card(p)


# ── 取证 ──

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
    sc.save_card(sc.card_skeleton(pack), sem_dir / "card_skeleton.json")
    n_fam = len(pack["families"])
    covered = sum(len(f["member_ids"]) for f in pack["families"])
    print(f"取证完成：字段 {len(pack['fields'])} 列；族候选 {n_fam} 个（覆盖 {covered} 列，仅供参考）；"
          f"用时 {time.time() - t0:.1f}s")
    for label, name in (("pack", "pack.json"), ("summary", "summary.md"),
                        ("card_skeleton", "card_skeleton.json")):
        print(f"{label}: {sem_dir / name}")
    return pack


def _write_profile(pack: dict, sem_dir: Path, dialect: str, scope: str) -> Path:
    script = sv.build_profile_script(pack, dialect, scope)
    sql_path = sem_dir / "profile.sql"
    sql_path.write_text(sv.render_script_sql(script), encoding="utf-8")
    return sql_path


def stage_profile(args) -> None:
    _, sem_dir = _paths(args)
    pack = _load_pack(sem_dir)
    sql_path = _write_profile(pack, sem_dir, args.dialect or "", args.scope or "")
    print(f"基础画像脚本已生成（方言 {args.dialect or pack['provenance'].get('dialect') or 'dws'}；"
          f"范围 {args.scope or '全表'}）: {sql_path}")


# ── 看证据 ──

def stage_fields(args) -> None:
    _, sem_dir = _paths(args)
    pack = _load_pack(sem_dir)
    rows = ev.filter_fields(pack, from_table=args.from_table, transform=args.transform,
                            type_kind=args.type_kind, usage=args.usage, hint=args.hint)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1 if len(rows) <= 40 else None))
        return
    print(ev.render_fields(rows, total=len(pack["fields"]), expressions=args.expressions,
                           limit=args.limit))


def stage_inspect(args) -> None:
    _, sem_dir = _paths(args)
    pack = _load_pack(sem_dir)
    text = ev.inspect_pack(pack, family=args.family or "", field=args.field or "",
                           search=args.search or "", limit=args.limit)
    print(text)
    if text.startswith("未找到"):
        sys.exit(1)


# ── 数据检查：记录与判主张 ──

def _read_text(inline: str, path: str, what: str) -> str:
    if inline:
        return inline
    if path:
        p = Path(path)
        if not p.exists():
            print(f"错误: {what}文件不存在 {p}", file=sys.stderr)
            sys.exit(2)
        return p.read_text(encoding="utf-8", errors="replace")
    return ""


def stage_log(args) -> None:
    _, sem_dir = _paths(args)
    pack = _load_pack(sem_dir)
    sql = _read_text(args.sql, args.sql_file, "SQL")
    result = _read_text(args.result, args.result_file, "结果")
    if not sql.strip():
        print("错误: 缺 SQL（--sql 或 --sql-file）", file=sys.stderr)
        sys.exit(2)
    if not result.strip():
        print("错误: 缺结果（--result 或 --result-file）——先执行 SQL，把结果如实记下来", file=sys.stderr)
        sys.exit(2)
    fields = [x for x in re.split(r"[,\s，]+", args.fields or "") if x]
    try:
        tables = sv.parse_result_text(result)
        entry = sv.make_check(pack, args.check, fields, args.purpose, sql, tables, scope=args.scope)
    except sv.CheckError as e:
        print(f"错误: {e}", file=sys.stderr)
        sys.exit(2)
    n = sv.append_log(sem_dir / "data_log.jsonl", entry)
    _judge(pack, sem_dir, args)
    v = pack["data_evidence"]["checks"][-1]["verdict"]
    print(f"已记录 C{n:03d} {sv.CHECK_LABELS.get(entry['check'], entry['check'])}"
          + (f"（{'、'.join(f['name'] for f in pack['fields'] if f['id'] in entry['fields'])}）"
             if entry["fields"] else "")
          + f" → {json.dumps(v, ensure_ascii=False)}")
    grain = _grain_ids(sem_dir)
    ms = sv.mandatory_status(pack, grain)
    print(f"必验门：行数 {'有' if ms['rows'] else '缺'}｜"
          + (f"所声明粒度键唯一性 {ms['grain_unique']}" if grain else "卡上还没声明粒度键")
          + f" → {'已验证' if ms['verified'] else '未验证'}")


def _grain_ids(sem_dir: Path) -> list:
    p = sem_dir / "card.json"
    if not p.exists():
        return []
    try:
        return (sc.load_card(p).get("row_type") or {}).get("grain_fields") or []
    except Exception:
        return []


def _judge(pack: dict, sem_dir: Path, args) -> None:
    entries = sv.read_log(sem_dir / "data_log.jsonl")
    sv.judge_checks(pack, entries)
    ev.save_pack(pack, sem_dir / "pack.json")
    (sem_dir / "verification_report.md").write_text(
        sv.render_verification_report(pack, _grain_ids(sem_dir)), encoding="utf-8")


def stage_report(args) -> None:
    _, sem_dir = _paths(args)
    pack = _load_pack(sem_dir)
    _judge(pack, sem_dir, args)
    de = pack["data_evidence"]
    print(f"已重判 {len(de['checks'])} 笔检查记录；行数 {de.get('rows')}")
    for e in de.get("errors") or []:
        print(f"  [判不了] {e['id']}: {e['error']}", file=sys.stderr)
    print(f"report: {sem_dir / 'verification_report.md'}")


# ── 卡：校验与渲染 ──

def stage_validate(args) -> None:
    _, sem_dir = _paths(args)
    pack = _load_pack(sem_dir)
    card = _load_card(args, sem_dir)
    errors = sc.validate_card(card, pack)
    st = sc.card_status(card, pack, errors)
    print(sc.format_errors(errors))
    ms = st["mandatory"]
    if st["status"] == "verified":
        print("状态: verified（行数与所声明粒度键的唯一性检查都已到位）")
    else:
        grain = {True: "唯一性成立", False: "唯一性被数据否证——请回头改粒度键", None: "未做唯一性检查"}
        print(f"状态: draft（必验门未齐：行数{'有' if ms['rows'] else '缺'}；"
              f"所声明粒度键{grain[ms['grain_unique']]}）")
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
    path = out_dir / "asset_manual.md"
    path.write_text(sc.render_manual(card, pack, round_no=args.round), encoding="utf-8")
    print(f"manual: {path}（状态 {sc.card_status(card, pack, errors)['status']}）")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="资产说明书（语义视角）入口：取证 → 模型分析（自己查数据）→ 本体卡 → 说明书初稿")
    p.add_argument("--dir", default="", help="制品目录（该资产全部原始制品；术加制品包必需，LTS/DQ/DDL 可选）。schema/checks 阶段可不填")
    p.add_argument("--output", default="./output/", help="输出基础目录（其下按规则组英文名建子目录）")
    p.add_argument("--stage", default="all", choices=STAGES,
                   help="阶段（省略=all：取证+概要+可选画像脚本+空卡骨架）")
    # profile
    p.add_argument("--dialect", default="", help="画像脚本方言：dws（默认，LIMIT）| oracle（FETCH FIRST）")
    p.add_argument("--scope", default="", help="画像范围/检查范围：目标表上的 WHERE 谓词文本，如 \"data_date = '2026-12-18'\"")
    # fields / inspect
    p.add_argument("--from", dest="from_table", default="", help="fields：只看来源于某张表的列（表名子串）")
    p.add_argument("--transform", default="", help="fields：按转换类型筛（direct/aggregate/pivot/window/case_when/value…）")
    p.add_argument("--type", dest="type_kind", default="", help="fields：按类型族筛（number/string/char1/date/datetime…）")
    p.add_argument("--usage", default="", help="fields：只看有某种用法的列（join/where/group_by）")
    p.add_argument("--hint", default="", help="fields：按列名形态线索筛（identity/measure/category/flag/time/technical）")
    p.add_argument("--expressions", action="store_true", help="fields：每列附上表达式")
    p.add_argument("--limit", type=int, default=400, help="fields/search：最多列出多少列")
    p.add_argument("--json", action="store_true", help="fields：输出原始记录（JSON）")
    p.add_argument("--family", default="", help="inspect：族候选编号，如 G01")
    p.add_argument("--field", default="", help="inspect：字段编号或列名，如 F012 / cust_id")
    p.add_argument("--search", default="", help="inspect：关键字（列名/中文名/表达式）")
    # log
    p.add_argument("--check", default="", help="log：检查类型（见 --stage checks）")
    p.add_argument("--fields", default="", help="log：检查涉及的字段（编号或列名，逗号分隔）")
    p.add_argument("--purpose", default="", help="log：这次检查要证明什么")
    p.add_argument("--sql", default="", help="log：SQL 原文（内联）")
    p.add_argument("--sql-file", default="", help="log：SQL 原文所在文件")
    p.add_argument("--result", default="", help="log：查询结果文本（内联）")
    p.add_argument("--result-file", default="", help="log：查询结果文本所在文件（表头一行+数据行；CSV/制表符/Markdown 表格；空行分表）")
    # card
    p.add_argument("--card", default="", help="validate/render：本体卡路径（默认 card.json）")
    p.add_argument("--round", type=int, default=1, help="render：第几轮（写进抬头）")
    return p


def main():
    parser = build_parser()
    args = parser.parse_args()
    if args.stage not in ("schema", "checks") and not args.dir:
        parser.error("--dir 必填（制品目录）")
    t0, stage = time.time(), args.stage
    try:
        if stage == "schema":
            print(sc.card_schema_doc())
        elif stage == "checks":
            print(sv.CHECK_CONTRACT)
        elif stage == "all":
            pack = stage_pack(args)
            _, sem_dir = _paths(args)
            sql_path = _write_profile(pack, sem_dir, args.dialect, args.scope)
            print(f"profile（可选的基础画像，纯统计）: {sql_path}")
        elif stage == "pack":
            stage_pack(args)
        elif stage == "profile":
            stage_profile(args)
        elif stage == "fields":
            stage_fields(args)
        elif stage == "inspect":
            stage_inspect(args)
        elif stage == "log":
            stage_log(args)
        elif stage == "report":
            stage_report(args)
        elif stage == "validate":
            stage_validate(args)
        elif stage == "render":
            stage_render(args)
    except SystemExit as e:
        _record(stage, "ok" if e.code in (0, None) else "error")
        raise
    _record(stage, "ok", asset=_asset_dir_name(args.dir) if args.dir else "")


if __name__ == "__main__":
    main()
